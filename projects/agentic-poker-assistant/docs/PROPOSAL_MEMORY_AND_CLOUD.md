# PROPOSAL - Long-term memory and cloud target (human answer A18)

> Superseded for hosting (cycle 32, A19, A20): the hosted design is `DESIGN_HOSTED.md`; its authentication (IAP), limits, prices and retention replace the Cloud Run parts here. The "828 passed" figure below was the suite count when this was written; the current suite is 1237.

Status: proposed, awaiting human approval. Paper only: no product code, PRD or DESIGN file was changed, no live eval was run,
no cloud resource exists (D5). Author: architect, cycle 30. Baseline reviewed: PRD (signed off), DESIGN.md (approved),
TEST_PLAN.md, DEPLOY_CLOUD_PLAN.md (cycle 29), and `src/poker_assistant/` as of commit 1c5e679.
Prices and free-tier figures below are recalled list prices and must be re-checked on decision day (same caveat as DEPLOY_CLOUD_PLAN.md).

## 1. Summary and recommendation

Adopt the spike approach with two modifications: (a) keep the memory code and the MCP integration in the repo and add
`memory_backend: none` (switch off, not remove); (b) because Cloud Run's filesystem is ephemeral and the tracer writes files only,
add a small trace sink (`stdout`) so traces reach Cloud Logging with a retention period, and add a no-code rule that the
hosted deployment is for one authorized group behind IAM, with sessions treated as capability tokens.

Why not remove long-term memory: FR-18 to FR-20, AC-16, AC-17 and NFR-11 are signed-off requirements, and FR-21/AC-18 (the one MCP
connection) has exactly one real use today, the memory store (`grep` of `mcp_client` shows it is imported only by `memory.py`).
Removing memory would also remove the MCP integration and force a new MCP use case, a redesign well beyond "half an increment".
Switching it off in the hosted mode meets the original intent there, and the local default (`mcp`) keeps every signed-off requirement true.

Recommended target: Google Cloud Run, stateless, `memory_backend: none`, max instances 1, IAM-required invocation.
Fly.io is demoted to an optional alternative (section 9).

Note on "original intent": the signed-off PRD does require cross-session memory (FR-18, FR-19). Intent and PRD differ for the hosted
product only; this plan resolves that by making persistence a per-deployment choice, not by editing the requirement away.

## 2. Verification of the spike findings (against the code)

| # | Spike finding | Result | Evidence |
|---|---|---|---|
| 1 | Agent runs with `agent.memory = None`; every `_memory_op` is skipped, sessions continue normally | CONFIRMED for `ask`/`end_session`, with a caveat | `agent.py:56-58` (`memory` optional, default None); `agent.py:90` `_memory_op` returns None when `self.memory is None`; `agent.py:106` `_memory_load` returns; `agent.py:133` `end_session` returns. Tests already cover it: `tests/test_agent_memory.py:37` (`memory=None`, system prompt untouched), `:125`, `:217`; the eval harness runs live items and then resets `live_agent.memory = None` (`evalkit/harness.py:366`). Caveat: `view_memory` and `wipe_memory` raise `MemoryUnavailable` when None (`agent.py:146-155`), and the API and CLI never run with None: `Service.__init__` always calls `open_memory` (`api.py:71-73`), the CLI likewise (`cli.py:78-79`). So "no store" today shows up as "memory unavailable" in `/memory`, `/wipe`, and notices (`api.py:38,78`, `cli.py:29,84-89`). That is the part that needs code |
| 2 | Only preferences are ever sent to the model; study log and recent hands are never used in answers | CONFIRMED | The only read path from the store into the agent is `load_preferences` (`agent.py:109`; no other caller: grep for `load_preferences`, `study_log`, `recent_hands` outside `memory.py` finds only `agent.py:109,145` docstring). `log_topics`/`log_hand` are write-only (`agent.py:138-141`); `view()` is used only by `/memory` (`memory.py:399-407`, `api.py:142`). The model sees the store only through `session.memory_block` (`session.py:116-127`): preferences (seeded from the store), hand state and summary, the last two being in-session data. Eval impact: the harness gives every item a fresh temp store (`harness.py:314-317`), so no stored preference is loaded in eval either; prompts and answers are identical with `none`. No live re-run is needed |
| 3 | Lost with no memory: preferences across sessions, study log and recent hands in `/memory`, the only MCP integration in that deployment. `note_preference` still works in session | CONFIRMED | In-session: `Agent._apply_helper` writes `session.preferences` (`agent.py:289-293`), `memory_block` sends it (`session.py:119-120`); persistence is only via `_write_preferences` which is a no-op without a store. MCP is used only by `open_memory` (`memory.py:435-438`, `mcp_client` imported nowhere else), so `none` means zero MCP connections, and `/health` `mcp` would report a value the schema does not define (see 4.3) |
| 4 | Approach: `memory_backend: none` in config next to `mcp | file`; `/memory` 200 "memory disabled", wipe succeeds, no "unavailable" notice, mocked tests; about half an increment | CONFIRMED as feasible; estimate adjusted to about one small increment | Seam exists: `MEMORY_BACKENDS = ("mcp", "file")` (`config.py:23`) validated at `config.py:163-166`; env override `PSA_MEMORY_BACKEND` (`config.py:93`); `open_memory` switches on it (`memory.py:427-438`). Touch points are 5 files (section 5), more than the spike assumed because `Service`, the CLI runtime, `Agent.view/wipe`, `/health` and the Dockerfile all assume a store. Still small |
| 5 | Cloud Run shape: stateless, `none`, traces to stdout, max instances 1, in-flight conversations end when the instance idles; locally `mcp` stays default | CONFIRMED with one correction | Sessions are a process dict with TTL 3600 s and cap 50 (`api.py:35,56,95-105`), so they end with the instance. Correction: traces do NOT go to stdout today. `Tracer.record` appends only to `<trace_dir>/YYYY-MM-DD.jsonl` (`trace.py:36-55`); `log_message` writes request lines to stderr only (`api.py:194`). On Cloud Run the container filesystem is in-memory and per instance, so file traces would vanish on idle and grow RAM. A stdout sink is a code change (about 15 lines plus tests). Default stays `mcp` (`config/default.yaml:43`) and the Dockerfile currently overrides to `file` (`Dockerfile:29`) |
| 6 | Traces still store question text, so a retention rule is needed | CONFIRMED, and worse than stated | `question_start` records the full `text` (`agent.py:168`); `DRAFT_CHARS = 4000` stores draft answers (`trace.py:11`); tool args and result summaries (200 chars) are stored. Only the API key is redacted (`trace.py:14-24`). Rule in section 7 |

Additional findings from the user-separation check (task request):

- `session_id` is chosen by the caller and is the only key into `Service.sessions` (`api.py:92-105`, `chat` at `api.py:118-137`). There is no
  route that returns a session's contents, but anyone who can reach `/chat` and supplies the same id continues that conversation: the
  model sees its history, summary, preferences and hand state and can quote them back. So a guessed or leaked id is a read and write
  handle on that session. CLI-style ids are only 8 hex characters (`cli.py:34-35`) and the API accepts any string up to 100 chars, so
  client-chosen ids like `user1` are trivially guessable.
- `POST /session/end` with a guessed id drops another user's session (`api.py:166-175`). `MAX_SESSIONS = 50` with LRU eviction
  (`api.py:36,102`) means one noisy client can evict everyone else's sessions. All requests share one lock (`api.py:54`), so one slow
  question delays all.
- `trace_id` returned to the caller embeds the session id (`agent.py:67`, `q-<sid>-<n>`); harmless alone, but it confirms ids.
- With `memory_backend: none` the persisted cross-user problem disappears (no global store, `DELETE /memory` wipes nothing shared). The
  remaining exposure is the in-RAM session table, bounded by session TTL and by who is allowed to call the service.
- The API has no authentication at all (`api.py`, whole file; DEPLOY_CLOUD_PLAN.md section 1). On Cloud Run this is closed by IAM (section 8).

## 3. Re-evaluation against directives and requirements

| Item | Effect of the proposal | Verdict |
|---|---|---|
| D1 (no live-play aid, responsible gambling) | Unchanged; `live_play_policy` untouched. Public/shared hosting should still use `refuse` | OK |
| D2 (no unaided numbers) | Preferences are not a number source (`session.py:124-126`); no change | OK |
| D3 (minimum complexity, nothing stubbed) | `none` is a real, tested mode, not a stub; adds a few branches, removes the need for storage infrastructure. Removing code instead would be a large change | OK |
| D4, D9 (secrets) | Unchanged: key from the Secret Manager injected as env var, passed explicitly to the client | OK |
| D5 (no cloud now) | This plan is paper only | OK |
| D6 (no leftover processes) | Unchanged; no server was started for this analysis | OK |
| D7 (sign-off for PRD and Design) | Amendments below are proposals; PRD and DESIGN need human approval and re-sign-off before they are edited | Action needed |
| D8 (model configurable) | Unchanged | OK |
| D10, D12 (live eval spend) | Not touched. No live run is needed, because eval uses its own temp store per item (finding 2). The harness guards stay as they are | OK |
| D11 (superseded by A13) | N/A | OK |
| FR-17 in-session memory | Unchanged in every mode | OK |
| FR-18, FR-19 persistent preferences and topics | Satisfied when `memory_backend` is `mcp` or `file` (default). In `none` mode not satisfied by design, so the PRD must say persistence is a configuration, not a fixed property | Amend wording |
| FR-20 view and wipe | In `none` mode: view shows an explicit "disabled" result, wipe is a no-op that succeeds, so the user-facing contract (nothing stored after a wipe) still holds | Amend wording |
| FR-21, AC-18 one MCP connection | Holds in `mcp` mode (default, local). In `none` mode no connection is opened. Needs a scoped wording, see 4.1 | Amend wording |
| FR-22 MCP degrade | Unchanged where MCP is used; not applicable when off | OK |
| NFR-11 privacy (memory local, no secrets, removable by wipe) | In `none` mode nothing persists, strictly stronger. But NFR-11 says nothing about traces, which are the remaining store of user text; add a trace sentence | Amend wording |

How the MCP requirement is met per mode: local default `mcp`: exactly one connection to the Memory server, tools listed, a call traced
(AC-18 tests unchanged, `needs_node` test unchanged). Hosted `none`: no connection and no node in the image. This is an explicit
waiver for that deployment, not a loss in the repo. If the human insists the hosted service also shows MCP, the only honest option is to
ship node and run the Memory server over an ephemeral in-RAM file, which is a single global graph again (the cross-user problem, no
durability), so it is rejected.

## 4. Proposed amendments (exact text; NOT applied)

### 4.1 PRD amendments (needs human approval and re-sign-off, D7)

Replace FR-18 with:
> FR-18: Post-session memory: when persistent memory is enabled (config `memory_backend` is `mcp` or `file`, the default for local use), at session end the agent shall persist to a local store (file or SQLite under the project data directory) the user's stated preferences (e.g. game type, stakes, answer length) and a short list of topics studied; it shall not persist hole-card hands verbatim beyond a configured count nor any secret. When `memory_backend` is `none` (hosted, shared deployments) nothing is persisted across sessions and in-session memory (FR-17) is unaffected.

Append to FR-19:
> FR-19: ... (applies when persistent memory is enabled; with `memory_backend: none` a new session starts with no stored preferences, by design).

Append to FR-20:
> FR-20: ... With `memory_backend: none`, view reports that persistent memory is disabled and wipe succeeds with nothing to do; neither reports an error.

Replace FR-21 second half and AC-18:
> FR-21: ... shall connect to exactly one MCP server ... (unchanged). The connection is used by the persistent-memory path, so it exists whenever `memory_backend` is `mcp` (the default). With `memory_backend` is `file` or `none` no MCP connection is opened and `/health` reports `mcp: off`.
> AC-18: With `memory_backend: mcp`, exactly one MCP connection is opened; its tools are listed; at least one tool call appears in a trace during the test. (New AC-18b: with `memory_backend: none` or `file`, no MCP connection is opened and no node process is started.)

Add to NFR-11:
> NFR-11: ... With `memory_backend: none` the product stores no user data across sessions. Traces contain question and draft-answer text; in any shared or hosted deployment they shall be kept only for a stated retention period (default 30 days) and shall never contain secrets.

Add acceptance criteria:
> AC-37: With `memory_backend: none`, `GET /memory` returns 200 with `memory: "disabled"`, `DELETE /memory` returns 200, `/memory` and `/wipe` in the CLI print that memory is disabled and exit 0, no "memory unavailable" notice appears, and no memory file is created. (FR-18, FR-20, NFR-11)
> AC-38: With `memory_backend: none`, a preference stated in a session is applied for the rest of that session and absent from a new session. (FR-17, FR-19)

Add to section 11 risks: "Hosted deployment waives cross-session memory and the MCP connection (documented configuration, see PROPOSAL_MEMORY_AND_CLOUD.md)". Section 13 Future Milestones, M2: "cloud service runs with `memory_backend: none` unless per-user storage and identity are added".

### 4.2 DESIGN amendments (needs approval; new ADR-23)

Add to 4.5 and section 7 (config table), and extend `/health`:

> `memory_backend` | `PSA_MEMORY_BACKEND` | `mcp` | `mcp` (Memory MCP server, JSONL fallback), `file` (JSONL only) or `none` (no persistent store: `open_memory` returns None, nothing is read, written or spawned; ADR-23)
> `trace_sink` | `PSA_TRACE_SINK` | `file` | `file` (JSONL under `trace_dir`), `stdout` (one JSON line per record on stdout, for platforms that collect logs) or `both`; ADR-23

Add to 4.10: `GET /memory` with `none` -> 200 `{"memory":"disabled","preferences":{},"study_log":[],"recent_hands":[]}`; `DELETE /memory` -> 200 `{"wiped":true,"memory":"disabled"}`; `/health` `mcp` gains the value `off` (backend `file` or `none`; today `file` reports `down`, which is misleading and is changed to `off` in the same increment).

> ### ADR-23: Persistent memory is a deployment setting; hosted mode runs with none (human A18)
> - Status: proposed
> - Context: Signed-off FR-18 to FR-20 require persistent memory and FR-21 gives the MCP connection one real use, the memory store. The human's original intent was no long-term memory, and a shared Cloud Run deployment has no durable disk and no user identity (one global store with three fixed entities, `session_id` is not an identity, `DELETE /memory` wipes everyone). Only preferences are ever sent to the model.
> - Options considered: (1) Remove long-term memory and its MCP use; (2) add `memory_backend: none`, keep code, default stays `mcp`; (3) keep memory in the cloud with a managed per-user store (Firestore keyed by an authenticated user) and real identity.
> - Decision: option 2. Hosted images set `PSA_MEMORY_BACKEND=none`; local runs keep `mcp`. Add a `stdout` trace sink for stateless hosts.
> - Consequences: no external storage or user separation work for the hosted service; MCP stays real and tested locally and is absent in the hosted mode; preferences are in-session only when hosted; one more config value to test. Option 3 stays available later (a new `MemoryStore` backend plus an identity layer) if per-user persistence is wanted; option 1 is rejected because it breaks FR-18 to FR-21 and AC-16 to AC-18 and leaves the MCP requirement without a use.

## 5. Code scope and risk (estimate only; no code written)

| File | Change | Lines (est.) |
|---|---|---|
| `config.py` | `MEMORY_BACKENDS += "none"`; `trace_sink` key with env `PSA_TRACE_SINK`, validate `file|stdout|both`; the `mcp_command` check already applies only to `mcp` (`config.py:165`) | 10 |
| `config/default.yaml` | Document `none`, add `trace_sink: file` | 3 |
| `memory.py` | `open_memory` returns `None` for `none` | 3 |
| `agent.py` | `view_memory`/`wipe_memory`: add `memory_enabled` property; with None return a disabled result instead of raising `MemoryUnavailable` (keep raising for a store that truly fails); no other change, all other paths already skip on None | 10 |
| `api.py` | `Service`: `self.memory` may be None; `health` returns `mcp: "off"`; `get_memory`/`wipe_memory`/`close`/`_notice` guard None; `memory_degraded` checks guarded | 20 |
| `cli.py` | Same guards in `Runtime` (`cli.py:78-95`), `/memory`, `/wipe`, `memory`, `wipe` print "Persistent memory is disabled" and exit 0 | 15 |
| `memory.py` `mcp_status` | `file` returns `off` instead of `down` (affects an existing assertion in `tests/test_mcp_status.py`, update) | 3 |
| `trace.py` | `stdout` sink: print `json.dumps(rec)` to stdout, flush; flush per line; optional text-off switch not included | 15 |
| `Dockerfile` | `PSA_MEMORY_BACKEND=none`, `PSA_TRACE_SINK=stdout`; drop the `/data` volume dirs and memory file env | 5 |

Total about 85 lines of product code plus tests, one increment (the spike's half-increment is optimistic because of the API/CLI/health
guards). Risk: low. Existing behavior is untouched when the backend is `mcp` or `file` (default path); the biggest risk is a missed None
guard raising `AttributeError`, which the 500 handler would turn into a generic error. The `mcp_status` rename (`down` to `off`) is the only
visible change for existing users and needs an explicit test and a DESIGN 4.10 edit. No prompt, tool, gate or eval code changes, so answer
quality and the eval gate are unaffected and no live run is required (D10, D12 untouched).

## 6. Test plan (mocked, no network, no node)

Unit:
- U-1 config: `memory_backend: none` accepted, `PSA_MEMORY_BACKEND=none` overrides, empty `mcp_command` allowed for `none`; unknown value rejected; `trace_sink` validation.
- U-2 `open_memory(cfg none)` returns None and never imports `mcp_client` (assert module not loaded or `MCPClient` monkeypatched to fail if constructed).
- U-3 `Agent` with None store: `view_memory`/`wipe_memory` return the disabled result (no raise); `ask` and `end_session` write nothing; `note_preference` applies in session and `memory_block` carries it (extends `test_agent_memory.py:37`).
- U-4 `Tracer` stdout sink: one valid JSON line per record on stdout, redaction applied, `both` writes both, `file` unchanged.

Integration / API (handler tests on port 0):
- IT-A `GET /memory` -> 200 `memory: disabled`; `DELETE /memory` -> 200 `wiped: true`; no stderr notice; no memory file created under a tmp `memory_file`; no subprocess spawned (patch `subprocess.Popen`/`MCPClient` to fail).
- IT-B `/health` `mcp: off` with `none` and with `file`; `mcp: up` unchanged with the fake MCP server in `mcp` mode (existing tests keep passing).
- IT-C two sessions A and B: preference in A is not visible in B or in a new session after `POST /session/end`, and the model call for B carries no `Preferences:` line (via `ScriptedLLM.calls`).
- IT-D session isolation facts as tests that document behavior: a different id never sees another's context; same id continues (so the id is a capability); `/session/end` of one id leaves the other; the 51st session evicts the oldest (existing behavior, now asserted).

E2E (subprocess, `PSA_LLM=mock`, `timeout=`):
- E2E-A `chat` via stdin with `PSA_MEMORY_BACKEND=none`: `/memory`, `/wipe` (with `y`), `/quit` exit 0, text says disabled, no data directory created.
- E2E-B `serve` on an ephemeral port started and stopped in the same test, `/health` 200, `/chat`, `GET/DELETE /memory`; bound to 127.0.0.1.
- E2E-C container check (human-run, paper step in the rollout): `docker build`, run with `PSA_LLM=mock` and the hosted env, `/health` 200 `mcp: off`, container removed afterwards (as in DEPLOY_CLOUD_PLAN.md section 12).

Regression: the full existing suite (828 passed at the last gate) must pass unchanged except the one `mcp_status` assertion; the mocked
eval is rerun as a harness check only; AC-16, AC-17, AC-18, AC-19 tests stay green on the default backend. TEST_PLAN.md gets AC-37, AC-38 and
AC-18b rows (QA edits it, not this proposal).

## 7. Trace retention and privacy statement (proposed text for README and the service note)

What is stored: in the hosted deployment (`memory_backend: none`) the service keeps no user profile, preferences, study log or hand
history across sessions. In-progress conversations live only in the process memory of one instance for at most `session_ttl_s`
(1 hour, shorter if the instance goes idle) and are lost on restart or scale-to-zero.

Traces: every question is traced as JSON lines containing the question text, tool names and arguments, a 200-character summary of each tool
result, the draft answer text (up to 4000 characters), token counts, cost and latency, plus the session id. The API key and any `sk-ant-`
token are redacted. Traces do not contain IP addresses (Cloud Run request logs, written by the platform, may).

Where and how long: with `trace_sink: stdout` traces go to Cloud Logging. Set the log bucket retention explicitly (default 30 days for the
`_Default` bucket; this plan sets it to 30 days and recommends 14 when the service is shared beyond the owner). Add a log exclusion or a
separate bucket if the human wants shorter retention for `question_start` and `draft` records. No traces are kept on disk in the container.
Deleting traces on request: delete the matching entries or the bucket's logs by session id (the id is on every record).

Third parties: each question and its tool context is sent to the Anthropic API to produce the answer; the Anthropic data-retention terms
apply to that (confirm the terms for the account and workspace on decision day; this document does not restate them). Questions are not sent
anywhere else. Users should not type personal data or real-money live-hand details.

Rules: never log secrets (existing redaction plus the secret scan before push); no analytics; retention is changed only by the human.

## 8. Updated Cloud Run section (replaces the Cloud Run column and the persistence discussion of DEPLOY_CLOUD_PLAN.md if approved)

Shape: one Cloud Run service from the existing Dockerfile (about 330 MB image), stateless, `PSA_MEMORY_BACKEND=none`,
`PSA_TRACE_SINK=stdout`, `PSA_HOST=0.0.0.0`, `PSA_PORT=$PORT` (or container port 8787), `PSA_LIVE_PLAY_POLICY=refuse` if shared. No volume, no
GCS mount, no Firestore, no node.

Settings (recommended; verify flags with `gcloud run deploy --help` at decision time):
- `--min-instances=0` (scale to zero; expect a cold start of a few seconds, then in-RAM sessions are gone), `--max-instances=1` (sessions are in RAM and the agent holds one global lock, so more instances would split a conversation across instances and give wrong state; also a cost cap).
- `--concurrency=4` (the lock serializes questions anyway; a small number avoids idle waiting on one instance), `--cpu=1`, `--memory=512Mi` (image 330 MB is on disk; runtime RSS is small; raise to 1Gi if the equity helper shows memory pressure), `--timeout=120` (above `question_timeout_s` 60).
- `--no-allow-unauthenticated` (IAM-required invocation, see Auth).
- Secret: `ANTHROPIC_API_KEY` from Secret Manager via `--set-secrets`, runtime service account with `secretmanager.secretAccessor` on that one secret only; a dedicated Anthropic workspace key with a monthly spend limit (D4, D9, D12 second layer).
- `--session-affinity` is not needed with one instance. Graceful stop: the server handles SIGTERM (`api.py` `serve`), Cloud Run gives 10 s.

Auth:
- Closed by default: no unauthenticated invocation. Grant `roles/run.invoker` to the owner (and named group members) only.
- Callers: `gcloud run services proxy <service>` (runs a local authenticated proxy, simplest for a human), or `Authorization: Bearer $(gcloud auth print-identity-token)` for scripts. A browser UI would need IAP or a client; there is none, so out of scope.
- IAM identifies callers to the platform but the app still sees no identity. All authorized callers share one instance and one session table. Acceptable for the owner or a small trusted group; for users who must not see each other's chats, either use one service per user (Cloud Run scale-to-zero makes extra services nearly free) or add the optional hardening in 8.1.
- Rate and spend: `--max-instances=1` and `--concurrency` cap throughput; the Anthropic workspace limit is the hard cost ceiling (DEPLOY_CLOUD_PLAN.md section 9, unchanged).

8.1 Optional hardening for session separation (not needed for owner-only use; each about 10 to 20 lines plus tests, to be chosen by the human):
(a) server-issued session ids: `/chat` without `session_id` returns a random 128-bit id; require at least 16 characters when supplied; (b) bind a session to the caller's IAM identity header
(`X-Serverless-Authorization` is validated by the platform; the verified email is not forwarded by default, so this needs the ID token claims, more work, and is not recommended now);
(c) per-user services. Recommendation: do (a) only if more than one person will use the service.

Rollout (each a human decision point; none executed):
1. Human approves this proposal; PRD and DESIGN amendments are applied by the owners (D7) and the developer builds the increment (section 5), tests pass, mocked eval rerun as a harness check.
2. Human creates a GCP project with a billing budget and alerts (50, 80, 100 percent). Enable Cloud Run, Artifact Registry, Secret Manager APIs.
3. Create the Anthropic workspace, spend limit and service key; store it in Secret Manager (never in chat or files).
4. Build and push the image (human action) to Artifact Registry; record the digest. Local pre-flight: `docker build`, run with `PSA_LLM=mock` and the hosted env, check `/health` shows `mcp: off`, remove the container.
5. Deploy with the settings above; set the Cloud Logging bucket retention (30 days) before the first real question.
6. Grant `run.invoker`; call through `gcloud run services proxy`; check `/health` 200 with `llm: ok`; send one real question; compare cost line, trace in Cloud Logging and the Anthropic usage page.
7. Add an uptime check on `/health` (needs an identity token; use the Cloud Monitoring check with a service account, or skip and rely on the budget alert and manual check) and record the image digest.

Rollback: Cloud Run revisions; `gcloud run services update-traffic --to-revisions=<prev>=100`. Emergency stop: set max instances to 0 or delete the service, and revoke the Anthropic key. Teardown: delete the service, image, secret, log bucket and the project budget; confirm the billing page shows nothing. No memory data exists to clean.

Costs (order of magnitude, re-check): model cost dominates and is unchanged (about 0.01 USD per question typical, run 7: 54 asks for 0.5389 USD; hard cap 0.08 per question and the workspace limit).
Hosting on Cloud Run at personal usage: request and CPU/memory-seconds fit the monthly free tier, so about 0 USD; with a few thousand questions at 5 to 20 s each,
about 0 to 3 USD. Artifact Registry about 0.03 to 0.10 USD per month for one 330 MB image (first 0.5 GB is free, price recalled). Secret Manager one secret: free tier. Cloud Logging: traces are a few KB per
question, far below the free ingestion allowance, so about 0 USD. Total hosting about 0 to 3 USD per month; total including the API about 3 to 33 USD for 300 to 3,000 questions per month. Keeping one warm instance (`--min-instances=1`) would add about 15 to 25 USD per month and is not recommended: it gives longer-lived in-RAM sessions only.

## 9. Does Fly.io remain relevant

The current recommendation (DEPLOY_CLOUD_PLAN.md section 3) chose Fly.io because a Fly Volume keeps the single-writer JSONL memory file at zero code change.
With `memory_backend: none` that reason disappears, and the two remaining Fly advantages, a machine that stays up (longer in-RAM sessions) and a roughly equal low price, do not outweigh Cloud Run's built-in IAM-required
invocation (Fly has no native auth in front of the app) and scale-to-zero. Fly stays relevant in exactly two cases: (1) the human wants durable per-instance memory (`file`) with the least code, single user only, or (2) the human wants an always-on instance without cold starts. In both, auth must be added separately. Recommendation: demote Fly.io to a documented alternative; App Runner stays last.

## 10. Candidate answers for the human

- Answer 1 (recommended): "A18: approved. Add `memory_backend: none` and a `stdout` trace sink; hosted image runs with no persistent memory; local default stays `mcp`. Deploy target Google Cloud Run (IAM-required, max instances 1, trace retention 30 days). Apply the PRD (FR-18 to FR-21, NFR-11, AC-37, AC-38, AC-18b) and DESIGN (ADR-23) amendments, re-sign-off to follow." Choose this to keep every requirement true locally and get a simple, near-free hosted service.
- Answer 2 (conservative, fewer changes): "A18: approved with changes. Add `memory_backend: none` only, no new trace sink. Cloud Run with `PSA_TRACE_DIR` on the instance's ephemeral disk so traces vanish when the instance idles (retention equals instance life, no Cloud Logging copy); accept that cost and cache diagnostics are lost after idle. Owner-only access via IAM; session hardening not needed. Apply the PRD and DESIGN amendments except the trace parts." Choose this for the smallest change and the strongest privacy, at the price of losing hosted observability and a memory-in-RAM growth risk (RAM filesystem; keep max instances 1 and rely on idle recycle).
- Answer 3 (remove memory): "A18: remove long-term memory entirely, including the MCP integration, from the product; pick a new MCP use case." Not recommended: it invalidates FR-18 to FR-22, AC-16 to AC-19, ADR-17 and several increments of tests, requires a new MCP selection and a re-signed PRD and DESIGN, and conflicts with D3 effort minimization. Choose it only if the original intent is firmer than the signed-off PRD.

Optional add-on to any answer: "Also add server-issued session ids (8.1a)" if more than one person will use the hosted service.

## 11. Open questions for the human

1. Who will use the hosted service: owner only, or a group? (drives 8.1 and `live_play_policy`)
2. Is a 30-day trace retention acceptable, or should question text be dropped from hosted traces (extra change: a text-off switch, about 10 lines)?
3. Approve applying the PRD and DESIGN amendments in section 4 (D7: signed-off documents)?
