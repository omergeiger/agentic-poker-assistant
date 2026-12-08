# Cycle 30 - architect - memory and cloud plan (A18)

## Delegation
Architect asked (docs only, D5, no key access) to verify the A18 spike findings and write a formal plan on switching long-term memory off for a hosted deployment.

## Report
Files: new docs/PROPOSAL_MEMORY_AND_CLOUD.md; DEPLOY_CLOUD_PLAN.md got a banner and one updated open item. PRD, DESIGN, TEST_PLAN and product code untouched. No server started, no live eval, no cloud resources.

Spike findings:
1. Agent runs with memory=None: confirmed (agent.py:90,106,133). Caveat: Service and CLI always open a store (api.py:71-73, cli.py:78-79), and view/wipe raise MemoryUnavailable with no store (agent.py:146-155).
2. Only preferences reach the model: confirmed (agent.py:109). Eval uses a fresh temp store per item (harness.py:314-317), so eval is unaffected.
3. Losses: confirmed. The MCP client is used only by open_memory (memory.py:435), so no memory means no MCP connection.
4. memory_backend: none: feasible but about 9 files and ~85 lines, one small increment rather than half.
5. Cloud Run shape: confirmed with a correction. Traces are file-only today (trace.py:36-55); a stdout sink (~15 lines) is needed.
6. Traces store question text (agent.py:168) and drafts up to 4000 chars (trace.py:11); only the key is redacted.

Session separation: session_id is caller-chosen and the only key (api.py:92-105); a guessed id continues or ends another user's session; MAX_SESSIONS=50 LRU lets one client evict others; API has no auth.

## Verdict
Adopt with modifications: switch memory off, do not remove it. Add memory_backend: none and a stdout trace sink; local default stays mcp. Cloud Run (IAM, max instances 1, scale to zero, 30-day trace retention, ~0-3 USD/month hosting). MCP requirement met in mcp mode (local); hosted mode waives it (AC-18 rescoped, new AC-18b). Fly.io demoted to an alternative. PRD/DESIGN amendments (ADR-23, AC-37, AC-38, AC-18b) proposed, not applied; D7 re-sign-off needed. Prices recalled, not verified.
