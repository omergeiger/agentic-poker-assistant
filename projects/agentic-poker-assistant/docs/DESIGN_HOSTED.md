# DESIGN_HOSTED - Hosted multi-user deployment on Google Cloud Run (human answers A18, A19)

Status: PROPOSED, paper only, awaiting human sign-off (section 15, Hosted sign-off gate H-D7). Author: architect, cycle 31.
No product code, PRD.md or DESIGN.md was changed or reopened; they stay approved. Changes are expressed as proposed
amendments (section 11). No cloud account or resource exists, nothing was spent (D5), no live eval was run, no server was
started (D6). The API key and the secrets file were not read (D4, D9).

Baseline read: `docs/PROPOSAL_MEMORY_AND_CLOUD.md` (A18), `docs/DEPLOY_CLOUD_PLAN.md`, `docs/DESIGN.md`, `docs/PRD.md`,
`Dockerfile`, `src/poker_assistant/api.py`, `session.py`, `trace.py`, `agent.py` (Reply), `config/default.yaml`.
Numbering used below continues the signed-off documents: highest existing items are ADR-22, FR-39, NFR-13, AC-37
(AC-37 is already taken by the PRD "no cloud resource in iteration 1" criterion, so the memory acceptance criteria that
the A18 proposal called AC-37/AC-38 are renumbered AC-38/AC-39 here). ADR-23 is the A18 memory decision, carried over.

## 1. Decisions taken by the human (A19, not re-litigated)

- Hosted mode runs `memory_backend: none` (code kept; local default stays `mcp`, so the MCP integration remains), traces go to
  stdout and so to Cloud Logging, platform is Google Cloud Run: stateless, scale to zero, max instances 1. In-progress
  conversations live in RAM and end when the instance idles or restarts.
- Users: the admin (the human) plus a group controlled by an enable-list.
- Traces keep question text for 30 days; users are told by a one-line notice at session start and in the API docs.
- Live play: hosted uses D1 as amended (default `warn`, ADR-21).

What this document adds: identification and authentication, user management without redeploy, session ownership, per-user and
global rate and cost limits, the notice and retention configuration, and the increments, tests, rollout, cost and risks.

## 2. Target architecture

```mermaid
flowchart LR
  U[User client: curl or script, HTTPS] -->|Bearer token| H
  subgraph INST[Cloud Run instance, max instances 1, stateless, scale to zero]
    H[Handler: auth, then limits, then lock] --> S[Service: session table with owner]
    S --> A[Agent, memory none]
    A -->|HTTPS, key passed explicitly| AN[Anthropic API]
    S --> T[Tracer, stdout sink]
    H -.reload every 30 s.-> UF[(users.json, mounted secret volume)]
  end
  SM[(Secret Manager: psa-users, anthropic key)] -->|volume read on access| UF
  SM -->|env at instance start| A
  T -->|stdout JSON lines| CL[(Cloud Logging bucket psa-traces, 30 days)]
  ADM[Admin: gcloud secrets versions add] --> SM
```

Request order inside the process (all before the global agent lock, so a rejected request never waits behind a slow question):
1. Parse and size-check the request (existing 64 KB cap).
2. Authenticate: `Authorization: Bearer <token>` -> SHA-256 -> lookup in the enable-list -> `User` or 401.
3. Per-user and global rate limit, daily cost budgets -> 429 / 503 with `Retry-After`.
4. Take the lock; resolve the session and check ownership (404 if not the caller's); run `Agent.ask`.
5. Record the actual cost of the answer against the user's and the global daily budget.

Only `/health` is reachable without a token, and in hosted mode it returns just `{"status": ...}` (no model name, no version, no
table state), so an anonymous scanner learns nothing and cannot reach the model.

## 3. Identification and authentication (item 1)

### 3.1 Options compared

| Criterion | A. Cloud Run IAM invoker list (`--no-allow-unauthenticated`, `roles/run.invoker` per user) | B. App-level allowlist with per-user hashed bearer tokens (recommended) |
|---|---|---|
| Who may call | Principals with a Google identity and the invoker role; every request must carry a Google-signed ID or access token (source 1) | Anyone holding a token the admin issued |
| Client effort | Users need a Google account and a way to mint short-lived tokens (gcloud, or `gcloud run services proxy`); not workable for non-technical group members and for scripts without Google libraries | One static header; works with curl and any HTTP client |
| Does the app know who called | No by default. The platform checks IAM before the request reaches the container (source 1); the app sees no verified identity unless it validates the Google token itself, which needs a Google auth/JWT dependency (D3 cost) | Yes: the token maps to a user id the app controls |
| Per-user limits and session ownership (items 3, 4) | Not possible without the identity above | Native: the user id is the key |
| Add or remove a user | IAM policy binding change, no redeploy, but needs GCP IAM rights and a Google account for each user; propagation time not retrieved (unverified) | Edit the enable-list secret, no redeploy (section 4) |
| Public endpoint exposure | None: unauthenticated requests are rejected by the platform before reaching the app | Public URL; every route except `/health` rejects bad tokens with a cheap 401 and no model call; spend is bounded by limits and the workspace limit |
| Dependency on org policy | None | Needs the service to allow unauthenticated invocation; source 1 says this is possible "if your organization policy allows it". If the project's org policy forbids it, option B cannot be used as designed (open decision D-3) |
| Revocation speed | Minutes (IAM) | Within one reload interval (30 s target) |
| New code | None | About 120 lines plus an admin script (section 12) |

### 3.2 Recommendation

Option B: an app-level enable-list with per-user hashed bearer tokens, with the Cloud Run service allowing unauthenticated
invocation at the platform layer and the app authenticating every route except `/health`. Reasons: it is the only option that
gives the app a trusted user id, which items 3 and 4 need (ownership and per-user budgets); it works for non-Google users and
plain HTTP clients; and it keeps revocation and onboarding in the admin's hands without a deploy. IAM invoker stays the right
answer for an owner-only deployment and remains available as an extra layer if the org policy allows both (defense in depth),
but then the caller must pass the Google token in a header that does not collide with the app token; whether Cloud Run
supports a second header for that was not found in the page fetched (source 1 does not mention it), so it is unverified and is
not part of the design.

### 3.3 Token and record format

- Token: `psa_` plus 32 random bytes, URL-safe base64 (about 43 characters, 256 bits). Generated offline by
  `scripts/psa_users.py add <user_id>`, shown once to the admin, delivered to the user out of band. The token is never stored or logged
  by the service.
- Stored value: SHA-256 hex of the token. A fast hash is adequate because the secret is 256 bits of randomness (no dictionary
  attack applies); comparison uses `hmac.compare_digest`.
- Enable-list (JSON, one secret):
  ```json
  {"version": 1, "users": [
    {"id": "admin", "token_sha256": "<hex>", "enabled": true},
    {"id": "alice", "token_sha256": "<hex>", "enabled": true, "daily_cost_usd": 0.25}]}
  ```
  User id: `[a-z0-9_-]{1,32}`, unique, at most 15 users (keeps per-user session caps inside the global cap, section 5.3).
  Optional per-user `daily_cost_usd` overrides the default budget. Unknown keys are rejected so typos cannot silently disable a limit.
- Errors: missing, malformed, unknown or disabled token -> `401 {"error":{"code":"unauthorized","message":"missing or invalid token"}}`
  with `WWW-Authenticate: Bearer`; the message is identical in all four cases (no user enumeration). Failed attempts are traced
  with the token's first 6 characters of its hash only, never the token.
- Failed-auth throttle: more than 20 failed attempts per minute across the service -> 429 for unauthenticated requests until the
  window clears. Cloud Run's real client IP is not trusted for this (header handling not verified), so the throttle is global, not per IP.
- Admin is an ordinary user entry with id `admin`; no special routes exist. All admin actions are Secret Manager and Cloud Run operations.

## 4. User management without redeploy (item 2)

### 4.1 Mechanism (recommended)

The enable-list lives in one Secret Manager secret `psa-users`, mounted into the container as a file (secret as a volume, version
`latest`), for example `/secrets/psa-users/users.json`, with `PSA_USERS_FILE` pointing at it. Source 2 (Cloud Run secrets page,
fetched 2026-12-08) states: "When reading a volume, Cloud Run always fetches the secret value from the Secret Manager to use the
value with the latest version", while "Environment variables are resolved at instance startup time". So a volume with `latest`
picks up a new version without a new revision; an env-var secret would need a restart. (The page does not state the delay explicitly;
the 30 s figure below is the app's own polling interval, not a platform guarantee. Measure it in the first rollout, section 13.)

Admin procedure (paper; no step executed):
- Add or change a user: `scripts/psa_users.py add alice` prints the token once and writes the updated JSON to a local temp file
  (kept outside the repo) -> `gcloud secrets versions add psa-users --data-file=<file>` -> delete the temp file.
- Remove or suspend: `scripts/psa_users.py disable alice` (or remove the entry) -> same `versions add`.
- Keep at most 5 enabled versions; destroy old ones, so the secret stays inside the free active-version allowance (section 10).
- Command flags are written from the design, not verified against the CLI; check `gcloud secrets --help` at decision time.

### 4.2 Reload semantics (design contract, covered by tests)

- Load at startup. Missing, unreadable or invalid file at startup -> hosted mode fails closed: every route except `/health`
  answers `503 auth_unavailable`, `/health` reports `degraded`. No fallback to "allow all", ever.
- After startup the file is checked at most every `users_reload_s` (default 30) on the next request (no background thread: D3).
  A successful parse replaces the list atomically (swap one reference under a lock).
- A failed reload (partial write, invalid JSON, schema error) keeps the last good list and traces `users_reload_failed`; the admin
  sees it in Cloud Logging. A bad edit therefore never locks everyone out and never opens access.
- Removal or `enabled: false` takes effect on the first request after the next reload: the old token gets 401, and that user's
  sessions are dropped (owner no longer valid). Addition takes effect on the first request after the reload.
- Worst-case effective delay: reload interval (30 s) plus the platform's own refresh of the mounted file (not documented in the
  page fetched, unverified).
- Increasing a limit or changing the live-play policy is not part of this mechanism (section 9 and 6).

### 4.3 Alternatives considered

| Option | Redeploy needed | Cost and complexity | Verdict |
|---|---|---|---|
| Secret volume, `latest`, app polls (above) | No | One secret, free allowance (section 10); about 60 lines of loader | Recommended |
| Secret as env var | New revision per change (sessions lost) | Same secret; no reload code | Fallback if volume mounts are a problem; changes need `gcloud run services update`, about seconds, loses in-RAM sessions |
| Cloud Storage object read by the app | No | New bucket, IAM, client library dependency, stale-read and caching handling | Rejected: more moving parts than a secret volume (D3) |
| Firestore or other DB | No | Managed database, new dependency, contradicts the stateless decision | Rejected |
| Baked into the image | Rebuild and push | Zero runtime code | Rejected: ties onboarding to a deploy and puts hashes in the image |

## 5. Server-issued sessions bound to the user (item 3)

### 5.1 Today's behaviour (reason for the change)

`session_id` is chosen by the caller and is the only key into `Service.sessions` (`api.py:92-106`, `chat` at `api.py:117-137`);
`/session/end` drops any id (`api.py:166-174`); the table has a global cap of 50 with least-recently-used eviction (`api.py:36,102`).
Anyone able to call the API who knows or guesses an id continues, ends or evicts someone else's conversation, and the model can quote
that session's history back. (A18 proposal, section 2.)

### 5.2 Hosted behaviour

- `POST /session` (new, authenticated, no body) creates a `Session` whose id is `secrets.token_urlsafe(16)` (128 bits) and whose
  new field `owner` is the authenticated user id. Response `201 {"session_id": "...", "notice": "<section 7 text>"}`.
- `POST /chat` requires `session_id`. A client-chosen id is never created implicitly in hosted mode. Lookup is
  `sessions.get(sid)`; if the session is missing, expired, evicted or `session.owner != user.id`, the response is
  `404 {"error":{"code":"session_not_found","message":"no such session; start one with POST /session"}}`.
- `POST /session/end` follows the same rule: own session -> `200 {"ended": true}`; unknown or foreign -> the same 404.
- Why 404, not 403: a 403 would confirm that the id exists and belongs to someone else. Using one response for "does not exist",
  "expired" and "not yours" leaks nothing, and with 128-bit ids probing is infeasible anyway. The message and timing path are
  identical (the owner check happens in the same lookup, before any agent work).
- `GET/DELETE /memory`: authenticated; with `memory_backend: none` they touch no shared data (A18), so no cross-user effect exists.
- `trace_id` still embeds the session id (`q-<sid>-<n>`, `agent.py:67`); it is returned only to the owner, so it is not a leak. Traces gain a `user` field (section 7.3).
- Session caps: at most 3 open sessions per user (creating a fourth ends that user's least recently used one); global cap stays 50.
  With at most 15 users that is 45 sessions, below the global cap, so no user can evict another's session. If the global cap is
  still reached (config changed), the new `POST /session` gets `503 busy`, it never evicts someone else's session.
- Idle expiry: unchanged `session_ttl_s` (3600 s); in-RAM only, lost on idle or restart, which clients handle by the 404 above.
- Local and CLI behaviour (client-chosen ids, no auth) is unchanged when `hosted` is off.

### 5.3 Single-lock consequence

The service serializes every agent call (`api.py:54,129`). With a group, one slow question delays others by up to
`question_timeout_s` (60 s). Mitigation within this design: one in-flight question per user (a second concurrent request from the
same user gets 429 `busy`), and rate limits (section 6). A per-user agent or removing the global lock is out of scope.

## 6. Rate and cost limits (item 4)

All counters are in process RAM (a small `Limiter` object, thread-safe), which is viable because max instances is 1.

### 6.1 Limits and defaults (config, changeable only by redeploy; values are proposals for the human to confirm, D-4)

| Limit | Default | On exceed |
|---|---|---|
| Per user: requests per minute (sliding window, `/chat` only) | 10 | 429 `rate_limited`, `Retry-After` seconds until the oldest request leaves the window |
| Per user: one in-flight question | 1 | 429 `busy`, `Retry-After: 5` |
| Per user: daily cost (UTC day), sum of `Reply.cost_usd` | 0.25 USD (per-user override in the enable-list) | 429 `daily_budget_exceeded`, `Retry-After` seconds to the next UTC midnight; no model call |
| Per user: per question | existing `cost_cap_usd` 0.08, token totals, 8 steps, 60 s (unchanged) | existing degrade path |
| Global: requests per minute | 30 | 429 `service_busy` |
| Global: daily cost (UTC day) | 2.00 USD | 503 `service_budget_exceeded`, `Retry-After` to midnight |
| Global: failed authentications per minute | 20 | 429 (section 3.3) |
| Message size | 4000 chars (existing) | 400 |

Admission rule for the daily budgets: a question is admitted while `used < budget`; the answer's actual cost is then added
(`Reply.cost_usd`, `agent.py:43`). The overshoot is at most one question, bounded by the 0.08 USD per-question cap. Refusals,
redirects and canned replies cost 0 and count only toward the request-rate limit. Every limit hit is traced as a `limit` record
(user id, limit name) and returned as the structured error above, never a stack trace.

The proposed defaults give: a typical question costs about 0.01 USD (EVAL_REPORT run 7: 54 asks, 0.5389 USD; project data, not a
price), so 0.25 USD is about 25 typical or 3 worst-case questions per user per day; 2.00 USD is the whole group's ceiling per day.

### 6.2 What "in memory, max instances 1" means

- Correct while exactly one instance runs, which the service enforces with `--max-instances=1`.
- Counters reset whenever the instance restarts: a scale-to-zero after idle, a deploy, a crash or a platform move. The idle period is
  platform-controlled and was not retrieved (unverified). After a reset every user's daily and per-minute counters start at zero.
- Consequence: the "daily" budgets are really "per instance lifetime, within a UTC day". A holder of a valid token who can keep the
  instance cycling (it only goes idle when nobody sends requests, so this needs waiting, not attacking) could in the worst case spend
  the daily budgets once per instance lifetime. The per-user and global daily budgets are therefore soft protections against
  mistakes and runaway scripts, not a financial guarantee.
- The hard ceiling is the Anthropic workspace monthly spend limit (DEPLOY_CLOUD_PLAN section 9, layer 1), set by the human in the
  console, plus the platform budget alert. The design must not claim more than that.
- Optional strengthening, each a human choice (D-5): (a) `--min-instances=1` so the instance never idles (cost not retrieved:
  unverified, previously recalled as roughly 15 to 25 USD per month, do not rely on it); (b) at cold start, seed every user's used
  budget with a fraction (for example 50 percent) so resets cannot hand out a full budget again; costs one config value and a test,
  makes the first requests after idle more restrictive; (c) persist counters in a managed store (rejected here: breaks the
  stateless decision, adds a dependency).
- Restart also drops all sessions (section 5.2), so a daily budget lost to a reset never affects an open conversation.

## 7. Notice, traces and retention (item 5)

### 7.1 Exact notice wording (one line)

> Notice: your questions and the assistant's answers are logged for 30 days for operation and cost control, then deleted. Do not enter personal data or details of a live real-money hand. Nothing is saved between sessions.

Exact string constant `HOSTED_NOTICE` in code (one place, tested for equality). It is plain text, no digits other than "30" (it is
not part of any answer, so the output gate and D2 do not apply to it).

### 7.2 Where it appears

1. `POST /session` response field `notice` (every new session, the session start).
2. The first `POST /chat` response of each session carries the same `notice` field (clients that skip the session call or drop its
   body still show it once per session). Later turns omit it.
3. API documentation: a "Hosted API" section in `README.md` (and `docs/DEPLOY_LOCAL.md` pointer) that states the same sentence at
   the top of the endpoint list, plus the retention rule and that the admin can read traces.
4. Not inside `reply` text: the notice is a separate JSON field so it never passes through the gate, never alters answer format
   (loop-plugin:answer-format) and cannot change eval results. Open decision D-6 asks whether the human also wants it prepended to the first reply text for clients that print only `reply`.
5. The CLI is local-only and not changed.

### 7.3 What is logged and who can read it

Per question (existing `trace.py`): question text, tool names and arguments, 200-character result summaries, draft answer up to
4000 characters, tokens, cost, latency, session id, plus the new `user` id on every record. The API key and any `sk-ant-` token are
redacted (`trace.py:14-24`); the bearer token is never passed to the tracer and the request log line carries no headers
(`api.py:194`), enforced by a test. Platform request logs written by Cloud Run may contain client IPs (not traces; platform behaviour not
retrieved: unverified). Readers: the admin, through Cloud Logging IAM. Each question and its tool context also go to the Anthropic API;
Anthropic's retention terms apply and are not restated here (confirm on decision day).

### 7.4 Cloud Logging retention configuration (paper only)

Goal: exactly one copy of the service's stdout records, kept 30 days, nothing longer.
1. Create a log bucket `psa-traces` (region of the service) with retention 30 days.
2. Create a sink to that bucket with filter `resource.type="cloud_run_revision" AND resource.labels.service_name="poker-assistant" AND jsonPayload.type:*` (the JSON trace lines), and an exclusion on the `_Default` sink for the same filter, so trace lines are stored once.
3. Set the `_Default` bucket retention explicitly to 30 days as well (platform request logs and anything else).
4. Verify with `gcloud logging buckets describe` that `retentionDays` is 30 for both buckets before the first real question.
Source 3 (search result summary of the Cloud Logging docs, retrieved 2026-12-08) states that the `_Default` bucket and user-defined
buckets have configurable retention, that `_Required` is fixed at 400 days, and that logs kept beyond the default period incur a
retention charge. Whether the default is 30 days was stated in the same summary; set it explicitly anyway. Exact gcloud flags are
not verified (`--help` on decision day). Per-entry deletion on a user's request is not guaranteed by this design (not verified that
Cloud Logging supports it); the user-facing promise is retention-based only, as the notice says.

### 7.5 Trace sink and RAM

`trace_sink: stdout` (A18, ADR-23) prints one JSON line per record. Found while reading `trace.py:36-55`: `Tracer.records` appends every
record to an in-process list that is never trimmed. On a long-lived hosted instance that list grows with the log volume (RAM on Cloud
Run). Increment H0 must make the list bounded (for example a `deque(maxlen=200)`, tests that read `tracer.records` use small runs)
or disabled when the sink is `stdout`.

## 8. Secrets (D4, D9)

- `ANTHROPIC_API_KEY`: Secret Manager, injected as an env var at instance start (pin a version: source 2 recommends pinning for env vars), runtime
  service account with `secretmanager.secretAccessor` on that secret only. Rotation: add version, new revision, revoke the old key.
- `psa-users`: second secret, mounted as a volume (section 4); the runtime service account gets accessor on it as well.
- User tokens exist only on the user's side and, once, on the admin's terminal; the service holds hashes only.
- No key or token in the image, build args, logs or traces; the pre-push secret scan is unchanged.

## 9. Live play policy in hosted mode (D1)

Hosted default is `warn` (code default, ADR-21): the question is answered and the fixed study-advisor warning is appended; the
responsible-gambling note stays. The admin switches a deployment to `refuse` (canned refusal, no model call, cheaper) by setting
the non-secret env var `PSA_LIVE_PLAY_POLICY=refuse` on the service: `gcloud run services update <service> --update-env-vars PSA_LIVE_PLAY_POLICY=refuse`
(flag spelling to be verified on decision day). This creates a new revision with the same image: no rebuild or image push, but it
is a revision change, so the instance restarts, in-RAM sessions end (clients see 404 and start a new session) and the in-memory
counters reset. It is needed because the policy is read once when the agent is built (`agent.py:60,169`; `config.py:142`). Switching
without a revision change (reading the policy from the `psa-users` file on reload) is possible but needs the system prompt and agent
to become reloadable; not recommended for this iteration (D3) and listed as D-7. The policy is a per-deployment setting, not per user.
The eval harness always forces `refuse`, so the deployed value never changes eval results.

## 10. Cost estimate and price sources

Source list (all retrieved 2026-12-08 by me this cycle). Important limitation: the WebFetch tool returned only the page title and a
"content truncated" marker for the Cloud Run, Secret Manager, Cloud Logging and Artifact Registry pricing pages, so no figure comes
from a direct page read. Figures marked "search" come from the summary returned by WebSearch for queries about those pages and are
second-hand; they must be re-checked on the pricing pages on decision day. Figures I could not retrieve are marked unverified.

| # | Source URL | Retrieved | How |
|---|---|---|---|
| 1 | https://docs.cloud.google.com/run/docs/authenticating/overview | 2026-12-08 | WebFetch (page read) |
| 2 | https://docs.cloud.google.com/run/docs/configuring/services/secrets | 2026-12-08 | WebFetch (page read) |
| 3 | https://cloud.google.com/stackdriver/pricing and https://docs.cloud.google.com/logging/docs/routing/overview | 2026-12-08 | WebSearch summary (pricing page fetch truncated; routing page fetched but gave no retention values) |
| 4 | https://cloud.google.com/run/pricing | 2026-12-08 | WebSearch summary (page fetch truncated) |
| 5 | https://cloud.google.com/secret-manager/pricing | 2026-12-08 | WebSearch summary (page fetch truncated) |
| 6 | https://cloud.google.com/artifact-registry/pricing | 2026-12-08 | WebSearch summary (page fetch truncated) |

| Line | Figure | Source and status |
|---|---|---|
| Cloud Run request-based free tier per month (Tier 1 region) | 180,000 vCPU-seconds, 360,000 GiB-seconds, 2 million requests | Source 4, search; the free tier is applied as a spending discount at us-central1 Tier 1 prices (same summary) |
| Cloud Run requests beyond free tier | 0.40 USD per million | Source 4, search snippet; applicability to request-based billing not confirmed |
| Cloud Run CPU and memory unit prices beyond the free tier | unverified - not retrieved (snippets mixed instance-based and request-based labels) | Source 4 |
| Cloud Run warm instance (`min-instances=1`) monthly cost | unverified - not retrieved | none |
| Secret Manager | free: 6 active secret versions and 10,000 access operations per month; beyond: about 0.06 USD per active version per month and 0.03 USD per 10,000 accesses | Source 5, search (summary notes localized pages differ in structure) |
| Cloud Logging | 0.50 USD per GiB ingested; "First 50 GiB/project/month" appears in the results but the summary says it may apply only to a network-telemetry row, so whether 50 GiB is a general free allowance is unverified; retention beyond the default 0.01 USD per GiB per month; `_Required` 400 days, no storage charge | Source 3, search |
| Artifact Registry | free to 0.5 GB per month, then 0.10 USD per GB per month | Source 6, search |
| Anthropic model cost per question | about 0.01 USD typical, 0.08 USD hard cap | Project data (EVAL_REPORT run 7, `config/default.yaml`), not a price list; Anthropic list prices not quoted, unverified - not retrieved |

Estimate for 3,000 questions per month (high end of the group case), computed from the cited free tiers:

- Cloud Run compute: at an assumed 10 s of one vCPU per question, 30,000 vCPU-seconds and, at 0.5 GiB, 15,000 GiB-seconds (assumption, not
  measured), against free 180,000 and 360,000; requests 3,000 against 2 million. Inside the free tier, so about 0 USD on Cloud Run compute and
  requests if the search summary is right. Charges beyond the free tier cannot be computed: unit prices unverified.
- Secret Manager: 2 secrets, at most 5 live versions each is above the free 6 versions in total, so keep total active versions at 6 or fewer; accesses
  (volume reads and instance starts) are far below 10,000 per month; about 0 USD.
- Artifact Registry: image about 330 MB (DEPLOY_CLOUD_PLAN section 12), below the 0.5 GB free amount; about 0 USD. Two kept tags may exceed it, then about 0.10 USD per GB per month.
- Cloud Logging: at an assumed upper bound of 20 KB of trace per question, 3,000 questions is about 0.06 GiB per month, far below any ingestion allowance
  mentioned; even at 0.50 USD per GiB that is about 0.03 USD. Retention at the default period adds nothing; 30 days is that period (source 3).
- Anthropic API (dominant): 3,000 x 0.01 USD is about 30 USD per month typical; 300 questions about 3 USD; the limits cap it: global daily 2.00 USD
  (up to about 60 USD in a 30-day month if reached every day, and reset-prone, section 6.2) and the Anthropic workspace limit set by the human
  (suggest 20 to 30 USD to start) is the hard ceiling.
- Total: hosting about 0 to 1 USD per month, API about 3 to 30 USD, hard-capped by the workspace limit. The numbers that affect the total
  (Cloud Run unit prices, whether the 50 GiB logging allowance is general) are unverified; none of them can raise the bill by more than a few
  USD at this volume, but re-check before the human relies on "about 0".

## 11. Proposed amendments (NOT applied; PRD and DESIGN stay approved, D7)

### 11.1 PRD (needs human approval and re-sign-off)

Carry over from the A18 proposal section 4.1 (FR-18, FR-19, FR-20, FR-21, NFR-11 wording for `memory_backend: none`), with the
acceptance criteria renumbered because AC-37 exists:
- AC-18b: with `memory_backend` `none` or `file` no MCP connection is opened and no node process is started.
- AC-38 (was proposed AC-37): with `none`, `GET /memory` -> 200 `memory: "disabled"`, `DELETE /memory` -> 200, CLI `/memory` and `/wipe` say disabled and exit 0, no unavailable notice, no memory file.
- AC-39 (was AC-38): with `none`, a preference stated in a session applies for that session and is absent from a new one.

New requirements:
- FR-40: Hosted mode (config `hosted: true`) shall require `Authorization: Bearer` on every route except `/health`; tokens map to users in an enable-list stored as SHA-256 hashes; an unknown, disabled or missing token gets an identical 401; if the list cannot be loaded at startup, access is denied (fail closed).
- FR-41: The enable-list shall be reloadable without redeploying the service, with changes effective within the reload interval (default 30 s); a failed reload keeps the last good list.
- FR-42: In hosted mode sessions shall be created by the server with unguessable ids and bound to the creating user; any request for a session that does not exist or belongs to another user shall return the same 404 `session_not_found`; a user may hold at most 3 sessions.
- FR-43: In hosted mode the service shall enforce per-user request rate, per-user daily cost budget, one in-flight question per user and a global request rate and daily cost ceiling, returning structured 429 or 503 errors with `Retry-After` and making no model call when a limit is exceeded.
- FR-44: In hosted mode each new session response and the first chat response of a session shall carry the notice in section 7.1; the API documentation shall state the same.
- NFR-14: Hosted traces (which contain question and draft text) shall be kept at most 30 days (Cloud Logging bucket retention), shall carry the user id, and shall never contain secrets or bearer tokens.
- Risks (section 11 of the PRD): "Hosted counters are in RAM and reset on instance restart; the Anthropic workspace limit is the hard cost ceiling".
- AC-40: hosted mode rejects requests without a valid token with 401 and the model is not called; `/health` returns only status. (FR-40)
- AC-41: adding, disabling and removing a user in the enable-list takes effect without restart within the reload interval; an invalid file keeps the previous list; an invalid file at startup denies all. (FR-41)
- AC-42: user B cannot read, continue or end user A's session; B gets the same 404 as for a nonexistent id; B's per-user session cap does not evict A's sessions. (FR-42)
- AC-43: exceeding the per-user rate, in-flight, daily budget or global limits returns the specified status, code and `Retry-After`, with zero model calls. (FR-43)
- AC-44: `POST /session` and the first chat response contain the exact notice; the README Hosted API section contains it. (FR-44)
- AC-45: with `trace_sink: stdout` each trace record is one valid JSON line on stdout with the `user` field, redacted, and the bearer token never appears in stdout or stderr. (NFR-14, NFR-11)
- AC-46: the container image runs with the hosted env and `PSA_LLM=mock`, `/health` returns 200, a full authenticated session flow works, and the container is removed afterwards (human or developer local check, no push). (FR-40..44)

### 11.2 DESIGN (needs approval; ADRs continue after ADR-22)

Add to 4.10 (interfaces): `POST /session`, the hosted error table (401, 404, 429, 503) and `/health` minimal body in hosted mode. Add to
section 7 (config): `hosted` (`PSA_HOSTED`, default false), `users_file` (`PSA_USERS_FILE`), `users_reload_s` (30),
`rate_per_min` (10), `daily_cost_usd` (0.25), `global_rate_per_min` (30), `global_daily_cost_usd` (2.00), `max_sessions_per_user` (3), plus the
A18 keys `memory_backend: none` and `trace_sink`. Add to section 12 (cloud plan): pointer to this document.

- ADR-23 (carried over from A18): persistent memory is a deployment setting; hosted runs with `none`, local default stays `mcp`. Status: approved by A19 in principle, final with sign-off.
- ADR-24: Hosted authentication is an app-level enable-list of hashed per-user bearer tokens, not Cloud Run IAM invoker (section 3). Options: IAM invoker; app tokens; IAP or ID-token verification in app. Decision: app tokens. Consequences: a trusted user id for ownership and limits; the service URL is public and requires org policy to allow unauthenticated invocation; one small module; tokens must be issued and delivered out of band.
- ADR-25: The enable-list is a Secret Manager secret mounted as a volume and polled by the app every 30 s (section 4); fail closed at start, fail static on a bad reload. Options: env var, GCS object, database, baked in. Consequence: add and remove without redeploy at near-zero cost; delay depends on the platform file refresh (to be measured).
- ADR-26: Server-issued 128-bit session ids with owner binding; 404 for missing and foreign alike; per-user session cap (section 5). Options: client ids with prefix; 403; per-user services. Consequence: removes the capability-token weakness of client-chosen ids in hosted mode; legacy behaviour kept when `hosted` is off.
- ADR-27: In-memory per-user and global limiters, valid because max instances is 1; reset on restart is accepted and the Anthropic workspace limit is the hard cap (section 6). Options: stateless only; managed counter store; min-instances 1; cold-start seeding.
- ADR-28: Trace retention is 30 days via Cloud Logging bucket retention; question text kept (human A19); one-line notice at session start and in API docs (section 7). Options: drop question text; shorter retention.
- ADR-29: Hosted live-play policy is the existing env var, switched by a new revision (section 9). Options: reloadable policy; per-user policy.

## 12. Code scope and risk per increment (estimates; nothing written)

Ordered, each small, each ships its tests, each leaves the default (local, `hosted` off) behaviour unchanged. QA owns TEST_PLAN.md rows.

| Inc | Content | Files and lines (est.) | Risk |
|---|---|---|---|
| H0 | A18 increment: `memory_backend: none`, `trace_sink: stdout`, `mcp: off`, bound `Tracer.records`, Dockerfile hosted env | per PROPOSAL section 5: about 85 lines, plus `trace.py` list bound (5) | Low: missed None guard gives a 500; default path untouched |
| H1 | Hosted switch, `auth.py` (token hash lookup, enable-list loader with TTL reload, fail closed), `scripts/psa_users.py` (add, disable, list; offline), handler auth before lock, minimal `/health`, startup refusal to listen on a non-local address with `hosted` off is NOT added (would break the current Docker flow) | `auth.py` about 90, `api.py` about 30, `config.py` about 20, script about 70 | Medium: auth bug is a security bug; mitigated by fail-closed design and tests below |
| H2 | Server-issued sessions: `POST /session`, `Session.owner`, ownership check, per-user cap, 404 rules, `/session/end` rule, user in traces | `api.py` about 50, `session.py` 2, `agent.py`/`trace.py` about 10 | Medium: must keep local client-id mode intact; test both modes |
| H3 | `limits.py` (sliding window, in-flight, daily budgets, global ceiling, failed-auth throttle), wire into handler and `Service.chat`, record `Reply.cost_usd` | `limits.py` about 100, `api.py` about 30, `config.py` about 15 | Medium: lock and counter races; one lock, small code, injectable clock (same as `Service(clock=...)`) |
| H4 | Notice constant and fields, README Hosted API section, DEPLOY_LOCAL pointer, hosted Dockerfile env (`PSA_HOSTED=1`, `PSA_USERS_FILE`, no `/data` volume), TEST_PLAN rows | about 30 lines code, docs | Low |
| H5 | Local container check with `PSA_LLM=mock` and a temp users file (build, run, authenticated flow, remove; no push, no cloud) | no product code | Low; D6 cleanup required |

No prompt, tool, gate, golden-set or eval code changes, so answer quality and the eval gate are untouched and no live run is needed (D10, D12). The
full existing suite (828 passed at the last gate) must stay green.

Total new product code about 450 lines plus tests; one new dependency: none (stdlib `hashlib`, `hmac`, `secrets`, `json`).

## 13. Test plan (mocked: no network, no key, no node, no cloud)

Unit (clock injected, `ScriptedLLM` or `MockPolicyLLM`):
- U-auth: hash and compare; missing, malformed, unknown, disabled, wrong-scheme header all give the identical 401 body; `/health` open and minimal; hosted startup with a missing or invalid users file denies all (503) and never allows.
- U-allowlist (add/remove): write users file v1 (alice), request works; rewrite v2 adding bob, advance clock 31 s, bob works; v3 disables alice, advance clock, alice gets 401 and her sessions are gone; invalid JSON v4 keeps v3 and traces `users_reload_failed`; reload does not happen inside the interval.
- U-owner (ownership isolation): A creates a session; B `chat` with A's id gets 404 `session_not_found` with a body identical to a nonexistent id; B `/session/end` on A's id gets the same 404 and A's session still works; GET/DELETE `/memory` by B changes nothing of A; B creating more than 3 sessions never evicts A's; global cap gives 503 and does not evict; hosted `chat` with a client-chosen unknown id gets 404 and creates nothing; local mode (hosted off) still accepts client ids (regression).
- U-limits: per-user rate window with fake clock (10 pass, 11th gets 429 and `Retry-After`, passes after the window); in-flight 429 `busy` with two threads; per-user daily budget with `ScriptedLLM` reporting cost (admit until used >= budget, then 429 `daily_budget_exceeded`, zero further model calls via `ScriptedLLM.calls`), resets at UTC midnight on the fake clock; per-user override; global daily ceiling 503 for every user; global rate 429; failed-auth throttle; refusals cost 0; restart simulation (new `Service`) resets counters (documents section 6.2).
- U-notice: `POST /session` response `notice` equals `HOSTED_NOTICE` exactly; the first chat response has it, the second does not; the README Hosted API section contains the same string (static check); the reply text and gate output are unchanged (the notice is not in `reply`).
- U-memory-none: AC-18b, AC-38, AC-39 as in PROPOSAL section 6 (U-1..U-3, IT-A..IT-C).
- U-stdout: AC-45: one valid JSON line per record on stdout, `user` present, redaction applied, bearer token and `sk-ant-` strings never appear in stdout or stderr after a full authenticated flow (capture both streams), `Tracer.records` bounded.
Integration (handler on port 0): full flow `POST /session` -> `/chat` x2 -> `/session/end` with auth; 401 and 404 paths over real HTTP; request log lines contain no `Authorization` value.
E2E (subprocess, mock LLM, `timeout=`): `serve` with `PSA_HOSTED=1`, temp users file, ephemeral port, started and stopped within the test; E2E container check H5 with docker, container removed afterwards.
Regression: AC-16, AC-17, AC-18, AC-19 on the default backend; mocked eval as a harness check only.

## 14. Rollout (paper; every step a human decision point; none executed)

1. Human reviews this document, decides D-1 to D-8 (section 16), signs off (section 15). PRD and DESIGN amendments applied by their owners with re-sign-off (D7).
2. Developer builds H0 to H5; QA runs the mocked suite and H5; architect reviews each increment against this document.
3. Human creates a GCP project, billing budget with alerts, enables Cloud Run, Artifact Registry, Secret Manager, Cloud Logging. Check the org policy permits unauthenticated invocation (open decision D-3).
4. Create the Anthropic workspace with a monthly spend limit and a service key; store it as a Secret Manager secret; never in chat or files.
5. Admin generates tokens offline with `scripts/psa_users.py`, creates secret `psa-users`.
6. Create the Cloud Logging bucket, sink, exclusion and 30-day retention (section 7.4) before the first real question; verify `retentionDays`.
7. Push the image (human action) to Artifact Registry, record the digest. Deploy: `--max-instances=1`, `--min-instances=0`, concurrency about 4, 1 vCPU, 512 Mi, timeout above 60 s, allow unauthenticated at the platform layer, secrets (key as pinned env var, `psa-users` as volume), env `PSA_HOSTED=1`, `PSA_MEMORY_BACKEND=none`, `PSA_TRACE_SINK=stdout`, `PSA_HOST=0.0.0.0`, `PSA_PORT` matching the platform (all flags to be verified against `gcloud run deploy --help` on the day).
8. Smoke: `/health` 200; no-token call gets 401; authenticated session; one real question; compare cost line, Cloud Logging record and Anthropic usage.
9. Measure and record the real delay between `versions add` and the app seeing a change (section 4.2) and adjust `users_reload_s` or the doc.
10. Notify users with their tokens and the section 7.1 notice. Add uptime check and budget alerts.
Rollback: Cloud Run revisions, `update-traffic` to the previous revision. Emergency stop: disable all users in the secret (effective within the reload interval), set max instances to 0 or delete the service, revoke the Anthropic key. Teardown: delete service, image, both secrets, log buckets, sink, budget; check the billing page. Nothing durable to clean (no memory data).

## 15. Hosted sign-off gate (H-D7)

Implementation of this design starts only after human approval. Until the human records approval of this document:
- no hosted-mode product code (increments H0 to H5) is written or merged, no Dockerfile hosted variant is committed;
- no PRD or DESIGN edit is made; amendments in section 11 are applied only by their owners after approval, with re-sign-off (D7);
- no GCP project, billing account, Anthropic workspace, secret, registry or other cloud resource is created or touched (D5);
- no live eval is run (D10, D12); the mocked suite is the only test activity.
Approval must name the decisions in section 16 (or accept the proposed defaults). Any change the human requests to sections 3 to 9 is
made in this document first (new ADR), not in code.

Sign-off checklist (human ticks; architect, QA and PM review before):
- [ ] Auth choice accepted (ADR-24: app-level hashed tokens) or alternative chosen (D-1).
- [ ] User-management mechanism accepted (ADR-25: Secret Manager volume, 30 s poll) (D-2).
- [ ] Org policy permits unauthenticated invocation, or fallback chosen (D-3).
- [ ] Limit defaults accepted or changed (section 6.1) (D-4); reset-on-restart consequence understood and strengthening option chosen or declined (D-5).
- [ ] Notice wording approved, delivery as a JSON field or also in reply text (D-6).
- [ ] Live-play switch via env var and new revision accepted (D-7).
- [ ] 30-day question-text retention and retention-based (not per-entry) deletion accepted (D-8).
- [ ] Cost estimate seen with its unverified items; Anthropic workspace limit amount chosen (D-9).
- [ ] PRD amendments (11.1) and DESIGN amendments (11.2) approved for application by owners.
- [ ] Increment order H0 to H5 accepted; written approval recorded in human_directives or an answer id.

## 16. Risks and open decisions

Risks:
1. Public URL with app-level auth: an auth bug exposes the model and the API key budget. Mitigation: fail closed, identical 401, tests, global failed-auth throttle, workspace limit.
2. Counters reset on restart (section 6.2): daily budgets are soft; the Anthropic workspace limit is the only hard cap.
3. Bearer token leak (shared, pasted in chat or shell history): revoke by disabling the user, effective within the reload interval; tokens are not bound to a device.
4. Mounted-secret refresh delay not documented in what was fetched; if long, removal is slower than 30 s. Measured at rollout.
5. Single lock: one slow question delays the group (up to 60 s); mitigated by one in-flight per user and small group size.
6. Traces hold question text for 30 days and are readable by the admin; privacy depends on the notice and on retention being set before use. Per-entry deletion not guaranteed.
7. Unbounded `Tracer.records` list in RAM (section 7.5); fixed in H0.
8. Org policy may forbid unauthenticated Cloud Run services (source 1 wording); then option A or another host is needed.
9. Prices: several are second-hand or unverified (section 10); estimate is order of magnitude.
10. Live-play `warn` on a group service puts the "study tool, not for live play" responsibility on users; the human can switch to `refuse` (section 9).
11. Scope is a group of at most 15 users with one instance; more users or per-user persistent memory needs a different design (managed store and identity), not an extension of this one.

Open decisions for the human (proposed answer first):
- D-1 Auth: app-level hashed tokens (recommended) or Cloud Run IAM only (owner or Google-account users only; no per-user limits).
- D-2 User list: Secret Manager volume with 30 s polling (recommended) or env-var secret with a revision per change.
- D-3 Check the org policy allows unauthenticated invocation; if not, which fallback.
- D-4 Limit defaults: 10 requests/min, 0.25 USD/user/day, 2.00 USD/day global, 3 sessions per user (confirm or change).
- D-5 Reset-on-restart: accept (recommended with a workspace limit), seed at cold start, or `min-instances=1` (cost unverified).
- D-6 Notice delivery: JSON field only (recommended) or also prepended to the first reply text.
- D-7 Live-play switch: env var plus new revision (recommended) or a reloadable policy (more code).
- D-8 Trace retention: 30 days with question text (decided) and retention-based deletion only; or add a text-off switch.
- D-9 Anthropic workspace monthly limit amount.
- D-10 Whether to proceed to implementation (H-D7).
