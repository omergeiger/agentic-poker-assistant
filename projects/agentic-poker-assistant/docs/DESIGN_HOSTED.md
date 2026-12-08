# DESIGN_HOSTED - Hosted multi-user deployment on Google Cloud Run behind IAP (human answers A18, A19, A20)

Status: APPROVED (revision 3, approved after changes per human answer A21, cycle 33). Paper only. Author: architect.
Revision 2 replaced the app-level token authentication of revision 1 with Identity-Aware Proxy (A20). Revision 3 applies the A21 changes:
signed-JWT identity with signature verification in the MVP (H7 inside the build order, D-10), no unsigned-header fallback, External consent screen
accepted (D-11), notice last sentence reworded, limits wording made explicit, P1-P5 stay proposals only (D-12). No product code, PRD.md or
DESIGN.md was changed or reopened (they stay approved; each gets only a one-line pointer to this file). No cloud account or resource
exists, nothing was spent (D5), no live eval was run, no server was started (D6). The API key and the secrets file were not read (D4, D9).
This document holds all hosted requirements, ADRs and acceptance tests (A20 item 28); the A21 approval covers all of it.
Accepted open risks (A21): the cost of Cloud Billing budget alerts was not read (the AT-6 billing page check covers it); the IAP GA date is cited from the
Cloud Run release notes (S2), not from an IAP page.

Baseline read: `docs/PROPOSAL_MEMORY_AND_CLOUD.md` (A18), `docs/DEPLOY_CLOUD_PLAN.md`, `docs/DESIGN.md`, `docs/PRD.md`, `Dockerfile`,
`src/poker_assistant/api.py`, `session.py`, `trace.py`, `agent.py` (Reply), `config/default.yaml`.
Numbering continues the signed-off documents: highest existing items are ADR-22, FR-39, NFR-13, AC-37 (AC-37 is the PRD "no cloud
resource in iteration 1" criterion, so the A18 memory criteria are renumbered AC-38/AC-39 here). ADR-23 is the A18 memory decision.

## 1. Decisions taken by the human (A19, A20; not re-litigated)

- Hosted mode runs `memory_backend: none` (code kept; local default stays `mcp`), traces go to stdout and so to Cloud Logging, platform is
  Google Cloud Run: stateless, scale to zero, max instances 1. In-progress conversations live in RAM and end when the instance idles or restarts.
- Authentication (A20 item 1): Identity-Aware Proxy (IAP) enabled directly on the Cloud Run service (`--iap`; GA 2026-03-13, verified, source S2).
  Users sign in with Google in a browser. The enable-list is the IAP access list, managed by the admin in the console or gcloud, no redeploy.
  Dropped: token code (`auth.py`, `psa_users.py`), enable-list secret and reload, failed-auth throttle, org-policy questions (old D-2, D-3).
- Cost rule (item 2): zero fixed monthly infrastructure cost. No load balancer, no component with a fixed monthly charge; any such
  component is out of scope and flagged (section 10.3).
- Identity (item 4, A21 items 32/33): identity is the `email` claim of the signed `x-goog-iap-jwt-assertion`, accepted only after signature verification
  (section 3.5). `X-Goog-Authenticated-User-Email` is not a source of identity; if present it must equal the verified email, otherwise 401. No valid verified JWT
  = 401 (fail closed). Sessions are server-issued and bound to that email. Traces record the email.
- Limits (item 5, 6; A21 item 36 accepted as designed): service-wide only, no per-user quotas: 2.00 USD per UTC day, 30 questions per minute (`POST /session`
  counts toward the same window), one question at a time (a second concurrent question gets an immediate 429 `busy`); per-question
  caps unchanged. In-memory counters reset on restart (soft limits); the Anthropic workspace limit is the hard ceiling.
- Anthropic workspace (item 7): shared with the live eval (section 8.2).
- Client (item 8): MVP is H6, a minimal web chat page behind IAP.
- Notice (item 9): fixed at the top of the web page; separate `notice` field when an API session starts; README API section. Never in answer text.
- Live play: D1 as amended (default `warn`, ADR-21); switch by environment variable plus new revision (item 12, confirmed).
- Retention (item 13): question text and user email kept 30 days, deletion by retention only (confirmed).

## 2. Target architecture

```mermaid
flowchart LR
  B[User browser: Google sign-in] -->|HTTPS| IAP[IAP on the Cloud Run service]
  IAP -->|only caller allowed: IAP service agent, roles/run.invoker| H
  subgraph INST[Cloud Run instance, max instances 1, min 0, stateless]
    H[Handler: verified IAP JWT identity, then limits, then lock] --> S[Service: session table with owner email]
    S --> A[Agent, memory none]
    A -->|HTTPS, key passed explicitly| AN[Anthropic API]
    S --> T[Tracer, stdout sink]
    H --> W[GET /: static chat page]
  end
  ACL[(IAP access list: roles/iap.httpsResourceAccessor, set by admin)] --> IAP
  SM[(Secret Manager: anthropic key)] -->|env at instance start| A
  T -->|stdout JSON lines| CL[(Cloud Logging _Default bucket, 30 days)]
```

Request order inside the process (all before the agent lock, so a rejected request never waits behind a slow question):
1. Parse and size-check the request (existing 64 KB cap). In hosted mode, `POST` requires `Content-Type: application/json` and header `X-PSA-Client: web` (section 5.4).
2. Identity: verify the signed `x-goog-iap-jwt-assertion` and take its `email` claim (section 3.5); missing, invalid, expired or unverifiable -> `401 unauthenticated`, no model call.
3. Service-wide limits (section 6): per-minute window, daily budget; one-at-a-time by non-blocking lock acquire -> 429 or 503 with `Retry-After`.
4. Resolve the session and check the owner (404 if not the caller's); run `Agent.ask`.
5. Record the actual cost of the answer against the daily budget.

`/health` needs no identity (the Cloud Run startup probe is a platform call; behind IAP no outside client reaches it anyway) and returns only `{"status": ...}`.

## 3. Identification and authentication (A20 item 1, 3, 4)

### 3.1 Options considered (decided by the human in A20)

| Option | Verdict |
|---|---|
| A. Cloud Run IAM invoker list only | Rejected by A20: users need Google tokens, app gets no verified identity |
| B. App-level hashed bearer tokens (revision 1) | Superseded by A20: token code, enable-list secret, reload and throttle dropped |
| C. IAP enabled directly on the Cloud Run service (no load balancer) | Chosen. Google sign-in in the browser, access list managed outside the app, no fixed cost (S2, S3, S4) |
| D. IAP behind an external load balancer | Out of scope: a load balancer has a fixed monthly charge per the cost rule (S4 states load balancing charges apply); not priced here |

### 3.2 One-time setup for a project without an organization (paper; nothing executed)

Source S1 (Cloud Run page, retrieved 2026-12-08) lists three modes: inside the organization, outside the organization, no organization. The project
is likely a personal one (no organization), so:
1. Enable the IAP API (S1). Roles needed by the admin on the project: Cloud Run Admin, IAP Policy Admin, Service Account User on the service identity, IAP Settings Admin, OAuth Config Editor (S1).
2. Custom OAuth client is required. S5 (retrieved 2026-12-08): the Google-managed OAuth client "can only be used to manage access for internal users that are
   within an organization"; a custom OAuth configuration is required to manage external users and "web applications that are in projects that aren't in a Google Cloud organization".
3. Use the console for the first enablement (S1: "We recommend that you use the Google Cloud console when enabling IAP for the first time"; with gcloud in a project
   without an organization you may see the warning "may require initial setup via the Cloud Console" because OAuth clients cannot be created programmatically).
   Console path (S1): Cloud Run, the service, Security, "Require authentication", "Identity-Aware Proxy (IAP)"; then "Configure consent screen", audience type
   External, "Auto generate credentials" (S1: IAP then "automatically sets up the custom OAuth client for you at the project level"). Manual alternative: Google Auth Platform
   brand with Audience External, a Web application OAuth client with redirect URI `https://iap.googleapis.com/v1/oauth/clientIds/CLIENT_ID:handleRedirect`, applied with `gcloud iap settings set` (S1).
   An Internal brand does not work for outside users (S1: "Out-of-org access isn't supported when your custom OAuth client brand is set to internal").
4. First-time failure to know about (S1): "Setting IAM permissions failed" on first enablement in a new project; fix by enabling IAP again or setting the IAM policy by hand.
5. The OAuth client secret is held by the admin and IAP settings; it is not an app secret and never enters the image or repo.

### 3.3 Adding and removing users, including people outside an organization

- Console (S1): Cloud Run, the service, Security, IAP "Edit policy", add a principal. After the one-time OAuth setup, out-of-org principals are added the same way.
- gcloud (S1): `gcloud iap web add-iam-policy-binding --member=user:USER_EMAIL --role=roles/iap.httpsResourceAccessor --region=REGION --resource-type=cloud-run --service=SERVICE_NAME`; remove with the matching `remove-iam-policy-binding`
  (removal command spelling to be checked with `--help` on the day). Principals may be Google Accounts, Google Groups, service accounts or Workspace domains (S6, retrieved 2026-12-08); a Google Group managed by the admin is a convenient single entry.
- No redeploy and no app code are involved. How quickly a removal takes effect is not documented in the pages read: unverified, measured at rollout (AT-3).
- Each user needs a Google Account (a Gmail address is enough as far as the pages read state; the exact consent-screen behaviour for personal accounts is in section 16, risk 3).
- Programmatic access (curl, scripts) with IAP uses extra OAuth or ID-token steps (S5 says custom clients allow "Browser flow and Programmatic access"); this design targets the browser and the web page. Script access is not designed, not tested, not promised.

### 3.4 Lock-down: only the IAP service agent can invoke the service

- Deploy with `--no-allow-unauthenticated --iap` (S1); never `--allow-unauthenticated`, never `allUsers` or `allAuthenticatedUsers` on the service.
- Grant exactly one invoker: `roles/run.invoker` to `service-PROJECT_NUMBER@gcp-sa-iap.iam.gserviceaccount.com` (S1; the console grants it automatically, with gcloud it is explicit).
- S1: "Cloud Run enforces IAP policies before performing IAM checks on the IAP service account", and IAP applies to "all ingress paths, including default run.app URLs", so the default URL does not need to be disabled and
  keeping ingress at `all` is correct (an internal-only ingress would block browsers).
- Verification (AT-1, AT-2, run by the human at rollout, never skipped): `gcloud run services get-iam-policy` lists no `allUsers` or `allAuthenticatedUsers` and only the IAP service agent with `roles/run.invoker`;
  `gcloud run services describe` shows `Iap Enabled: true` (S1); an unauthenticated browser or curl request to the `run.app` URL does not return application content.
- Whether the service agent is the only principal that may carry the invoker role is a property of the IAM policy the admin controls; the app cannot check it. A later accidental `allUsers` grant would let anyone reach the container directly; because identity comes only from a signature-verified JWT (section 3.5), such a caller still cannot forge an identity (it can only spend what the limits allow before getting 401). Mitigation: the rollout check, a recorded policy snapshot, and JWT verification (D-10, decided).

### 3.5 Identity: how the app learns who is calling (A21 items 32/33, D-10 decided)

- Source: the `email` claim of the signed `x-goog-iap-jwt-assertion` header, accepted only after the signature has been verified. The app lowercases it and validates it as a plain email of at most 254 characters; it is the user id for ownership, traces and logs.
- `X-Goog-Authenticated-User-Email` is no longer a fallback and never a source of identity. If present it must equal the verified email (after stripping the `accounts.google.com:` prefix and lowercasing); a mismatch is traced as `identity_mismatch` and answered 401. If absent, nothing happens.
- No valid verified JWT (header missing, malformed, bad signature, wrong `iss` or `aud`, expired, `email` claim missing or invalid) -> `401 unauthenticated` with one identical body, zero model calls. Fail closed.
- Verification rules, from S8 (https://docs.cloud.google.com/iap/docs/signed-headers-howto, re-read and retrieved 2026-12-08):
  - `alg` must be `ES256`; any other value, including `none`, is rejected before any key is used. `kid` must match one key in the IAP key file.
  - Public keys: `https://www.gstatic.com/iap/verify/public_key-jwk` (JWK; the same keys as a `kid` dictionary at `.../public_key`). Cached in memory by `kid`; refetched at most once per 5 minutes and only when an unknown `kid` arrives or the cache is older than 1 hour (bounded refresh, so a flood of bad tokens cannot cause a flood of outbound fetches). If keys cannot be fetched and no cached key matches, fail closed (401); a fetch failure never lets a request through. Stale cached keys may keep verifying while the fetch fails.
  - `iss` must equal `https://cloud.google.com/iap`.
  - `aud` must equal `/projects/PROJECT_NUMBER/locations/REGION/services/SERVICE_NAME` for this Cloud Run service; configured by a non-secret config key (`iap_audience`), required when `hosted` is on (startup fails if hosted is on and it is unset).
  - `exp` must be in the future and `iat` in the past, each with 30 seconds of skew allowed; the token lifetime may not exceed 10 minutes plus twice the skew (S8).
- Dependency: ES256 needs ECDSA, which the standard library lacks. One new pinned dependency, `cryptography` (compiled wheel), accepted under D3 (A21). No hand-written cryptography. About 50 lines for the verifier plus a cached key fetch using `urllib`. The mocked tests never touch the network (section 14).
- Trust model: the lock-down (3.4) remains required (AT-1, AT-2), but identity no longer depends on it; the signature does.
- go/no-go (AT-4): the signed header must actually reach the container with IAP directly on Cloud Run. If no identity reaches the container, hosting stops and the question returns to the human. No load balancer fallback (cost rule, ADR-33).
- In local mode (hosted off) none of this applies; CLI behaviour is unchanged.

## 4. User management (replaces revision-1 section 4)

There is none in the app. The enable-list is the IAP access list (3.3), edited by the admin in the console or with gcloud. The app holds no user list, no token, no secret for users, no reload code.
Removing a user ends their access at IAP; the app also ends nothing by itself: a removed user's open sessions become unreachable (their email can no longer arrive) and expire by TTL.

## 5. Server-issued sessions bound to the user (A20 item 4)

### 5.1 Today's behaviour (reason for the change)
`session_id` is chosen by the caller and is the only key into `Service.sessions` (`api.py:92-106`, `chat` at `api.py:117-137`); `/session/end` drops any id (`api.py:166-174`); the table has a global cap of 50 with least-recently-used eviction (`api.py:36,102`). Anyone who knows or guesses an id continues, ends or evicts someone else's conversation.

### 5.2 Hosted behaviour
- `POST /session` (authenticated by IAP, no body) creates a `Session` with id `secrets.token_urlsafe(16)` (128 bits) and new field `owner` = the caller's email. Response `201 {"session_id": "...", "notice": "<HOSTED_NOTICE>"}`.
- `POST /chat` requires `session_id`; a client-chosen id is never created implicitly in hosted mode. If the session is missing, expired, evicted or `session.owner != email`, the response is `404 {"error":{"code":"session_not_found","message":"no such session; start one with POST /session"}}`. `POST /session/end` follows the same rule: own session -> `200 {"ended": true}`; unknown or foreign -> the same 404.
- Why 404, not 403: one response for "does not exist", "expired" and "not yours" leaks nothing; the owner check happens in the same lookup before any agent work, so body and timing path are identical.
- `GET/DELETE /memory` touch no shared data with `memory_backend: none`.
- `trace_id` embeds the session id (`q-<sid>-<n>`, `agent.py:67`) and is returned only to the owner. Traces gain a `user` field holding the email.
- Table cap: the global cap of 50 stays; when full, `POST /session` gets `503 busy` and never evicts another user's session. There are no per-user quotas (A20); the 30 per minute service limit also applies to `POST /session`, which bounds how fast one user can fill the table. Accepted for a small trusted group.
- Idle expiry unchanged (`session_ttl_s` 3600 s); in RAM only, lost on idle or restart; clients handle it through the 404.
- Local and CLI behaviour (client-chosen ids) is unchanged when `hosted` is off.

### 5.3 Single-lock consequence
The service serializes every agent call (`api.py:54,129`). "One question at a time" (A20) is exactly this: a second request while one runs gets `429 busy` with `Retry-After: 5` (non-blocking lock acquire in hosted mode) instead of waiting up to `question_timeout_s` (60 s).

### 5.4 Cross-site requests
IAP authenticates with a browser cookie, so another website could try to make a signed-in user's browser post to the service. Whether IAP cookies are `SameSite` is not in the pages read (unverified). Cheap stdlib defence in hosted mode: every `POST` must be `Content-Type: application/json` and carry `X-PSA-Client: web`; a cross-site page cannot send that custom header without a CORS preflight, and the service sends no CORS headers. Violations -> `400 bad_request`, no model call.

## 6. Limits (A20 item 5, 6): service-wide only

All counters are in process RAM (a small `Limiter` object, thread-safe, injectable clock), viable because max instances is 1.

| Limit | Default | On exceed |
|---|---|---|
| Questions per minute, whole service (sliding window over `POST /chat` and `POST /session`) | 30 | 429 `rate_limited`, `Retry-After` until the oldest request leaves the window |
| One question at a time, whole service | 1 | 429 `busy`, `Retry-After: 5` |
| Cost per UTC day, whole service, sum of `Reply.cost_usd` | 2.00 USD | 503 `service_budget_exceeded`, `Retry-After` seconds to the next UTC midnight; no model call |
| Per question (unchanged) | `cost_cap_usd` 0.08, token totals, 8 steps, 60 s | existing degrade path |
| Message size | 4000 chars (existing) | 400 |

Explicitly (A21 item 36): `POST /session` counts toward the 30-per-minute window like a question, and while one question is running a second concurrent question gets an immediate 429 `busy` (no waiting).

Admission rule: a question is admitted while `used < 2.00`; the answer's actual cost is then added (`Reply.cost_usd`, `agent.py:43`), so overshoot is at most one question, bounded by 0.08 USD. Refusals, redirects and canned replies cost 0. Every limit hit is traced as a `limit` record (email, limit name) and returned as the structured error, never a stack trace. A typical question costs about 0.01 USD (EVAL_REPORT run 7: 54 asks, 0.5389 USD; project data, not a price), so the daily ceiling is about 200 typical questions.

Counter resets (accepted, A20 item 6): counters live in RAM, so they reset when the instance restarts: scale to zero after idle (the idle period was not retrieved), a new revision (including the live-play switch, section 9), a crash, or a platform move. After a reset the daily budget is again 2.00 USD, so the "daily" budget means "per instance lifetime within a UTC day". These are soft limits against mistakes and runaway scripts, not a financial guarantee. The hard ceiling is the Anthropic workspace spend limit the human already set in the Console (section 8.2). Strengthening options (cold-start seeding, `min-instances=1`) are not adopted; `min-instances=1` has a fixed idle charge and is out of scope under the cost rule (section 10.3).

## 7. Notice, traces and retention (A20 items 9, 13)

### 7.1 Exact notice wording (one line)
> Notice: your questions and the assistant's answers, together with your Google account email, are logged for 30 days for operation and cost control, then deleted. Do not enter personal data or details of a live real-money hand. The assistant does not remember you between sessions.

Exact string constant `HOSTED_NOTICE` in code (one place, tested for equality). It is plain text and not part of any answer, so the output gate and D2 do not apply to it.

### 7.2 Where it appears
1. Web page: fixed at the top of the page for the whole session (always visible, sticky), rendered with `textContent`.
2. API: separate `notice` field in the `POST /session` response, i.e. whenever a session starts. Later turns omit it.
3. `README.md`: the "Hosted API" section states the same sentence at the top of the endpoint list, plus the retention rule and that the admin can read traces.
4. Never inside `reply` text (it never passes through the gate and cannot change eval results).
5. The CLI is local-only and unchanged.

### 7.3 What is logged and who can read it
Per question (existing `trace.py`): question text, tool names and arguments, 200-character result summaries, draft answer up to 4000 characters, tokens, cost, latency, session id, plus the new `user` field with the account email on every record. The API key and any `sk-ant-` token are redacted (`trace.py:14-24`). Request log lines carry no header values (`api.py:194`), enforced by a test, so the email is in traces only and in whatever Google's own request logs and audit logs hold (not retrieved: unverified; the notice therefore says "logs"). Readers: the admin, through Cloud Logging IAM. Each question and its tool context also go to the Anthropic API; Anthropic's retention terms apply and are not restated (confirm on decision day).

### 7.4 Cloud Logging retention (simplified in revision 2)
Verified facts (S9, S10, retrieved 2026-12-08): the `_Default` bucket in a project has a default retention of 30 days and is configurable from 1 to 3650 days; user-defined buckets also default to 30 days; `_Required` is fixed at 400 days. Logs retained for the default period "don't incur a retention cost"; ingestion is charged beyond a free allotment (S11, section 10).
Cloud Run writes container stdout to Cloud Logging, which the `_Default` sink stores in the `_Default` bucket. So the 30-day rule needs no custom bucket, sink or exclusion (all dropped; fewer parts, no cost). Steps (paper):
1. Before the first real question run `gcloud logging buckets describe _Default --location=global` and confirm `retentionDays: 30` (S10 shows this command shape).
2. To make the choice explicit and drift-proof, set it: `gcloud logging buckets update _Default --location=global --retention-days=30` (S9 gives this command with another value; retention changes apply going forward, not retroactively).
Consequence: the 30 days apply to everything in `_Default` (all project logs). Per-entry deletion on request is not provided; the promise to users is retention-based only, as the notice says.

### 7.5 Trace sink and RAM
`trace_sink: stdout` prints one JSON line per record. `Tracer.records` (`trace.py:36-55`) appends every record to an in-process list that is never trimmed; on a long-lived hosted instance it grows. Increment H0 bounds it (for example `deque(maxlen=200)`; tests that read `tracer.records` use small runs) or disables it when the sink is `stdout`.

## 8. Secrets and the Anthropic workspace (D4, D9, A20 item 7)

### 8.1 Secrets
- `ANTHROPIC_API_KEY`: Secret Manager, injected as an env var at instance start with a pinned version (S12), runtime service account with `secretmanager.secretAccessor` on that one secret. Never in the repo, image, build args, logs or traces; the pre-push secret scan is unchanged. Rotation: add a version, new revision, revoke the old key.
- No user secrets exist (IAP). The OAuth client secret belongs to IAP settings (3.2 step 5).

### 8.2 Shared workspace (the human's choice for the current small-group phase, revisit when scaling)
The hosted service uses the same Anthropic workspace and key as the live eval, under the spend limit already set in the Console. Consequences, stated so the human accepts them knowingly:
1. One spend limit covers both: heavy hosted use can exhaust it and block an eval run (and an eval run can block the hosted service).
2. Spend is not separated on the Anthropic bill; hosted and eval costs cannot be told apart there. Separation is only possible from the app's own traces and the eval ledger.
3. The eval's code-level 5.00 USD cap (`data/eval_spend.jsonl`, D10) counts eval runs only; hosted spend is invisible to it, so the cumulative eval cap does not protect the shared workspace limit.
4. Rotating or revoking the key (for example after a leak) stops both.
Revisit trigger: more than the current small group, or any hosted spend that approaches the workspace limit. Then create a separate workspace and key for hosting (one config change, no code).

## 9. Live play policy in hosted mode (D1; A20 item 12 confirmed)
Hosted default is `warn` (code default, ADR-21): the question is answered and the fixed study-advisor warning is appended. The admin switches to `refuse` (canned refusal, no model call, cheaper) by setting the non-secret env var `PSA_LIVE_PLAY_POLICY=refuse`, for example `gcloud run services update <service> --update-env-vars PSA_LIVE_PLAY_POLICY=refuse` (flag spelling to be verified on the day). This creates a new revision from the same image: no rebuild. The instance restarts, in-RAM sessions end (clients see 404 and start a new session) and the counters reset. Needed because the policy is read once when the agent is built (`agent.py:60,169`; `config.py:142`). It is a per-deployment setting. The eval harness always forces `refuse`.

## 10. Cost estimate and price sources (D2: every figure below was read on the official page)

Retrieval note: the WebFetch summarizer returned only the page title for the Cloud Run and IAP pricing pages in cycle 31 and again at the start of this cycle. The official pages were then downloaded directly (HTTP GET of the same official URLs, HTML converted to text locally) on 2026-12-08, and the figures below were read from that text. All pages were readable; none is unreadable.

### 10.1 Sources
| # | Source URL | Retrieved | Used for |
|---|---|---|---|
| S1 | https://docs.cloud.google.com/run/docs/securing/identity-aware-proxy-cloud-run (page "Last updated 2026-12-03 UTC") | 2026-12-08 | Enabling IAP directly, org modes, OAuth client, access list, invoker, limitations |
| S2 | https://docs.cloud.google.com/run/docs/release-notes | 2026-12-08 | "March 13, 2026: Configuring Identity-Aware Proxy (IAP) directly on Cloud Run ... is now GA" (the IAP release-notes page as fetched showed only the April 7, 2025 Preview entry; the Cloud Run notes are the GA evidence) |
| S3 | https://cloud.google.com/iap/pricing | 2026-12-08 | IAP charges |
| S4 | https://cloud.google.com/run/pricing | 2026-12-08 | Cloud Run prices |
| S5 | https://docs.cloud.google.com/iap/docs/custom-oauth-configuration | 2026-12-08 | When a custom OAuth client is required |
| S6 | https://docs.cloud.google.com/iap/docs/enabling-cloud-run | 2026-12-08 | Direct is recommended and avoids load balancer costs; principals; X-Serverless-Authorization |
| S7 | https://docs.cloud.google.com/iap/docs/identity-howto | 2026-12-08 | Identity headers |
| S8 | https://docs.cloud.google.com/iap/docs/signed-headers-howto | 2026-12-08 | JWT verification details |
| S9 | https://docs.cloud.google.com/logging/docs/buckets | 2026-12-08 | Retention default and update command |
| S10 | https://docs.cloud.google.com/logging/quotas (section "Logs retention periods") | 2026-12-08 | Retention table (`_Default` 30 days, configurable) |
| S11 | https://cloud.google.com/logging/pricing (page titled Google Cloud Observability pricing; https://cloud.google.com/stackdriver/pricing returns the same content) | 2026-12-08 | Logging prices |
| S12 | https://docs.cloud.google.com/run/docs/configuring/services/secrets | 2026-12-08 | Secrets as env var are resolved at instance start; pin versions |
| S13 | https://cloud.google.com/secret-manager/pricing | 2026-12-08 | Secret Manager prices |
| S14 | https://cloud.google.com/artifact-registry/pricing | 2026-12-08 | Artifact Registry prices |

### 10.2 Verified prices
| Product | Verified figure (USD) | Source | Fixed monthly charge? |
|---|---|---|---|
| IAP | "Identity-Aware Proxy includes a number of features that can be used to protect access to Google Cloud-hosted resources ... at no charge. Networking and compute charges apply for required load balancing." Paid (Chrome Enterprise Premium): proxying non-Google Cloud resources, customizing IAP, device attributes, custom access levels. Direct IAP on Cloud Run needs no load balancer (S6: "avoids additional load balancer costs") | S3, S6 | No. See risk 4 on "customizing IAP" |
| Cloud Run, request-based billing, Tier 1 (us-central1 listed first) | CPU active 0.000024 per vCPU-second; memory active 0.0000025 per GiB-second; requests 0.40 per million. Free tier (us-central1 pricing, per billing account per month): 180,000 vCPU-seconds, 360,000 GiB-seconds, 2 million requests, applied as a spending discount at Tier 1 prices. Instances not set as minimum are not charged while idle. "Requests denied by IAM policy are not billed" | S4 | No at min instances 0 |
| Cloud Run idle rate for minimum instances | 0.0000025 per vCPU-second and 0.0000025 per GiB-second while idle. For illustration only (arithmetic on these rates, 1 vCPU and 0.5 GiB kept warm for a 30-day month, 2,592,000 s): about 9.72 USD per month | S4 | YES, fixed in effect: out of scope (10.3) |
| Cloud Run networking | 1 GiB free outbound data transfer within North America per month; beyond that "Google Cloud networking pricing" (not read: responses here are small text) | S4 | No |
| Cloud Run Ambient networking sidecar | 10 USD per month per sidecar (billed per container instance lifetime, none when scaled to zero); not used | S4 | Not used |
| Secret Manager | Active versions: first 6 free, then 0.000082192 per hour per version (about 0.06 per month); access operations: first 10,000 per month free, then 0.03 per 10,000; management operations free; destroyed versions free; rotation notifications 3 free then 0.05 | S13 | No |
| Cloud Logging | Storage 0.50 per GiB, first 50 GiB per project per month free, "includes up to 30 days of storage in log buckets"; retention 0.01 per GiB per month only for logs retained more than 30 days; `_Required` bucket has no storage charge; Log Router no charge | S11 | No |
| Artifact Registry | Storage: first 0.5 GiB-month free, then 0.000136986 per GiB-hour (about 0.10 per GiB-month); data transfer within the same location free | S14 | No (usage-based) |
| Anthropic API | not a Google price; about 0.01 per question typical, 0.08 hard cap per question | project data (EVAL_REPORT run 7, `config/default.yaml`) | No |

Not read and not needed by this design: Cloud Monitoring and uptime-check pricing (the design adds no uptime check: an IAP-protected `/health` cannot be probed from outside without a Google login, so the revision-1 uptime check is dropped), Cloud Billing budget alert pricing (the doc page was not read: unverified; budget alerts are recommended but their cost is stated as unverified).

### 10.3 Fixed monthly charges, flagged, all out of scope under the cost rule
- External load balancer (needed only for IAP-on-load-balancer, option D): not used; S3 states load balancing charges apply.
- `min-instances` of 1 or more: idle rate above, about 9.72 USD per month for 1 vCPU and 0.5 GiB. Not used (`--min-instances=0`).
- Cloud Run Ambient networking sidecar (10 USD per sidecar per month while an instance runs): not used.
- Committed use discounts (a commitment): not used.
- Chrome Enterprise Premium features of IAP (customization, custom access levels, device attributes, proxying non-Google Cloud resources): not used. Open question whether the custom OAuth consent branding falls under "customizing IAP": the pages read show it as a standard setup step with no charge mentioned (risk 4).
- Serverless VPC Access connector (compute charge, S4): not used.
Anything later that adds one of these must stop and go to the human first.

### 10.4 Estimate for 3,000 questions per month (high end of the group case; computed from 10.2)
- Cloud Run: assume 10 s of one vCPU and 0.5 GiB per question (assumption, not measured): 30,000 vCPU-seconds and 15,000 GiB-seconds against free 180,000 and 360,000; 3,000 requests against 2 million. Inside the free tier: 0 USD. Even at the service ceiling of 2.00 USD per day (about 6,000 typical questions per month) the same assumption gives 60,000 vCPU-seconds, still free. Beyond the free tier one vCPU-second costs 0.000024 and one GiB-second 0.0000025.
- Secret Manager: 1 secret, keep 6 or fewer active versions (destroy old ones): 0 USD; accesses far below 10,000.
- Artifact Registry: image about 328 MB (DEPLOY_CLOUD_PLAN section 12, measured as 328 MB on the Mac; the stored compressed size was not measured), below the 0.5 GiB free amount for one tag; a second tag may pass it, then about 0.10 USD per GiB-month.
- Cloud Logging: assumed 20 KB of trace per question, 3,000 questions is about 0.06 GiB per month, inside the 50 GiB free allotment and inside the 30-day included retention: 0 USD.
- IAP: 0 USD (S3).
- Anthropic API (dominant, shared workspace): 3,000 x 0.01 is about 30 USD per month typical; 300 questions about 3 USD; capped per day service-wide at 2.00 USD (soft, resets possible) and hard by the workspace limit already set.
- Total fixed monthly infrastructure cost: 0 USD. Variable Google cost at this volume: 0 USD within free tiers, assumptions stated; API 3 to 30 USD.

## 11. Hosted requirements, acceptance criteria and ADRs (single home; PRD.md and DESIGN.md only point here, D7)

### 11.1 Requirements (approved, A21)
Memory requirements carried over from the A18 proposal section 4.1 (FR-18, FR-19, FR-20, FR-21, NFR-11 wording for `memory_backend: none`), criteria renumbered because AC-37 exists:
- AC-18b: with `memory_backend` `none` or `file` no MCP connection is opened and no node process is started.
- AC-38: with `none`, `GET /memory` -> 200 `memory: "disabled"`, `DELETE /memory` -> 200, CLI `/memory` and `/wipe` say disabled and exit 0, no unavailable notice, no memory file.
- `/health` `mcp` value `off` (H0, review note): MCP not configured, either `memory_backend` `none` (no store) or `file` (JSONL only). It supersedes the `down` that DESIGN.md 4.3 gives a working file-only store; `up|degraded|down` are unchanged for `mcp`. DESIGN.md stays untouched (A21).
- AC-39: with `none`, a preference stated in a session applies for that session and is absent from a new one.

Hosted requirements:
- FR-40: Hosted mode (config `hosted: true`) shall identify the caller only from the `email` claim of the signature-verified `x-goog-iap-jwt-assertion` (ES256, issuer, audience, `exp`); the unsigned email header is never a source and, if present, must match; a request without a valid verified identity shall get `401 unauthenticated` and no model call; the app shall contain no token, user-list or password code. `/health` is open and returns only status.
- FR-41: In hosted mode sessions shall be created by the server with unguessable ids and bound to the creating email; a request for a session that does not exist or belongs to another email shall return the same 404 `session_not_found`; the table never evicts another user's session.
- FR-42: In hosted mode the service shall enforce, service-wide, 30 questions per minute, one question at a time and 2.00 USD per UTC day, returning structured 429 or 503 errors with `Retry-After` and making no model call when a limit applies.
- FR-43: In hosted mode the notice (7.1) shall appear fixed at the top of the web page for the whole session, in a separate `notice` field of the `POST /session` response, and in the README API section; never in answer text.
- FR-44: In hosted mode the app shall serve a minimal web chat page at `GET /` (text box, conversation, notice, new-session button), stdlib HTML and JavaScript only, no framework, no external resource, no login code.
- NFR-14: Hosted traces (question and draft text, user email) shall be kept at most 30 days (Cloud Logging `_Default` retention), shall carry the email, and shall never contain secrets.
- NFR-15: The hosted deployment shall have zero fixed monthly infrastructure cost: no load balancer and no component with a fixed monthly charge (10.3).
- Risk text for the PRD risk list (kept here): "Hosted counters are in RAM and reset on restart; the Anthropic workspace limit, shared with the live eval, is the hard cost ceiling."

Acceptance criteria:
- AC-40: hosted mode rejects a request without a valid signed IAP JWT (missing, bad signature, wrong `aud`, wrong `iss`, expired) with 401 and the model is not called; a mismatching unsigned email header gives 401; `/health` returns only status. (FR-40)
- AC-41: user B cannot read, continue or end user A's session; B gets the same 404 body as for a nonexistent id; a full table gives 503 and evicts nothing. (FR-41)
- AC-42: exceeding the per-minute, one-at-a-time or daily limit returns the specified status, code and `Retry-After` with zero model calls. (FR-42)
- AC-43: `POST /session` response `notice` equals `HOSTED_NOTICE`; the served page contains it in a fixed top element; the README Hosted API section contains it; no reply text contains it. (FR-43)
- AC-44: `GET /` returns the page with a strict CSP, no external URL, no `innerHTML` use for untrusted text; POSTs without the JSON content type and `X-PSA-Client` header get 400. (FR-44, 5.4)
- AC-45: with `trace_sink: stdout` each trace record is one valid JSON line on stdout with the `user` field, redacted, and no `Authorization`, cookie or key value appears in stdout or stderr. (NFR-14, NFR-11)
- AC-46: the container image runs with the hosted env and `PSA_LLM=mock`, `/health` returns 200, a full session flow works with a locally signed ES256 test token verified by the unchanged product verifier (ADR-30; the test key is mounted from outside the image), and the container is removed afterwards (local check, no push). (FR-40..44)

Deploy-time acceptance tests (human at rollout, paper now; each result recorded in TEST_PLAN):
- AT-1 lock-down: policy has no `allUsers` or `allAuthenticatedUsers`, only the IAP service agent as invoker, `Iap Enabled: true`.
- AT-2 anonymous: an anonymous request to the `run.app` URL gets no application content.
- AT-3 access list: uses a real second Gmail account (D-11): not on the list it is refused; after the admin adds it, it works with no redeploy; after removal it is refused again; record the delay. If the consent screen's "Testing" publishing status restricts outside users, add them as test users or publish the app; what happened is recorded in TEST_PLAN at rollout.
- AT-4 identity (go/no-go): a listed user's session works, the signed JWT reaches the container, verification succeeds with the deployed `aud`, and the trace `user` equals their email. If no identity reaches the container with IAP directly on Cloud Run, hosting stops and returns to the human (no load balancer).
- AT-5 retention: `retentionDays` of `_Default` is 30; the notice is visible at the top of the page.
- AT-6 limits and cost: one real question, compare cost line, Cloud Logging record and Anthropic usage; billing page shows no fixed-charge line.

### 11.2 Amendments to PRD and DESIGN
Not applied. PRD.md and DESIGN.md get one pointer line each, "Hosted deployment: see docs/DESIGN_HOSTED.md (approved, revision 3)", and nothing else; this file is the only home of hosted FR, NFR, AC and ADR text. Config keys the build adds (listed here, not in DESIGN.md): `hosted` (`PSA_HOSTED`, default false), `rate_per_min` (30), `global_daily_cost_usd` (2.00), plus the A18 keys `memory_backend: none` and `trace_sink`, and `iap_audience` (`PSA_IAP_AUDIENCE`, required when `hosted` is on). Build task: new dependency `cryptography` (exact pin in `requirements.txt`) and the allowed-pins list in `tests/test_requirements.py` (`ALLOWED`) must be updated in the same increment (H1), otherwise that test fails.

### 11.3 ADRs (numbers continue after ADR-22)
- ADR-23 (carried from A18): persistent memory is a deployment setting; hosted runs with `none`, local default stays `mcp`. Status: accepted (A19, A21).
- ADR-24: Hosted authentication is IAP enabled directly on the Cloud Run service. Status: accepted (A21). Supersedes the revision-1 ADR-24 (app-level hashed tokens), superseded by A20. Options: IAM invoker only; app tokens; IAP via load balancer (fixed cost, rejected); IAP direct (chosen). Consequences: Google sign-in, no auth code; the access list lives outside the app; needs a one-time console setup with a custom OAuth client in a project without an organization (External consent screen accepted, D-11); the app cannot verify the lock-down itself, which is why identity rests on the verified JWT (ADR-30).
- ADR-25: The enable-list is the IAP access list (`roles/iap.httpsResourceAccessor`), managed by the admin in console or gcloud. Status: accepted (A21). Supersedes the revision-1 ADR-25 (secret volume with polling), superseded by A20. Consequence: no reload code; removal delay unmeasured.
- ADR-26: Server-issued 128-bit session ids bound to the caller's email; 404 for missing and foreign alike; table full -> 503, no eviction of others. Status: accepted (A21; revised: per-user session cap dropped with per-user quotas).
- ADR-27: Service-wide in-memory limiter (30 per minute, one at a time, 2.00 USD per UTC day); resets on restart accepted; workspace limit is the hard cap. Status: accepted (A21; revised: per-user limits dropped).
- ADR-28: Trace retention 30 days via the `_Default` bucket default, no custom bucket or sink; question text and email kept; deletion by retention only. Status: accepted (A21; revised: simpler than revision 1).
- ADR-29: Live-play policy is the existing env var, switched by a new revision. Status: accepted (A21; confirmed by A20).
- ADR-30 (revised in revision 3): Identity is the `email` claim of the ES256-verified `x-goog-iap-jwt-assertion`; the unsigned email header is not a fallback and must match if present; no valid JWT = 401. Options: trust the unsigned header behind the lock-down (revision 2 recommendation, rejected by A21: contradicts Google's "must validate" guidance and fails open on lock-down drift); verify the JWT with `cryptography` (chosen); hand-written P-256 (rejected: custom cryptography). Consequences: one new pinned dependency (D3), about 50 lines, key cache with bounded refresh, fail closed on key-fetch failure, `iap_audience` config required; identity no longer depends on the lock-down, which stays required. Status: accepted (A21, D-10).
- ADR-31: Web client MVP is one stdlib-served page, same origin, strict CSP, custom-header CSRF defence. Status: accepted (A21).
- ADR-32: The hosted service shares the Anthropic workspace and key with the live eval (8.2). Status: accepted (A21); the human's choice for the small-group phase.
- ADR-33: Zero fixed monthly infrastructure cost is a design constraint; components with a fixed charge are out of scope and flagged (10.3). Status: accepted (A21; A20).

## 12. Web client (H6) and expansion proposals (A20 item 8)

### 12.1 MVP (H6)
- `GET /` returns one HTML document with inline CSS and JavaScript (stdlib string constant, no file serving, no framework, no external font or script, no login code: IAP already signed the user in).
- Behaviour: on load or on the new-session button the page calls `POST /session`, shows the fixed notice bar at the top from the page's own server-rendered text (and the `notice` field), then a conversation list, a text box and a send button. Send posts `/chat`; the answer is shown as text (`textContent`, never `innerHTML`). Errors (401, 404, 429, 503, non-JSON such as an expired IAP session redirect) show a short plain message and, for 404, offer a new session; 429 and 503 show the retry time from `Retry-After`.
- Headers on the page: `Content-Security-Policy` with a per-response nonce (`default-src 'none'; script-src 'nonce-...'; style-src 'nonce-...'; connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'`), `X-Content-Type-Options: nosniff`, `Cache-Control: no-store`.
- The page keeps no transcript in browser storage; closing the tab ends the conversation on the client side.
- Size estimate: about 150 lines of HTML and JS, about 20 lines of server code.

### 12.2 Expansion tiers
The earlier tiers T1-T5 were suggested by Claude Opus outside the loop; their text is not in the repository (only the human directive mentions them), so they could not be reviewed line by line. Instead the team proposes its own tiers below. Proposals only, nothing is built, each needs a human decision and, where marked, a cost check against the zero-fixed-cost rule.

| Tier | Proposal | Needs | Cost rule check |
|---|---|---|---|
| P1 | Admin usage view: daily cost and question counts from the trace lines (a saved Cloud Logging query, no new service) | none | No cost |
| P2 | Web page comfort: copy answer, mobile layout, transcript download held in the browser only (no server storage) | stdlib JS | No cost |
| P3 | Structured hand form (cards, position, stack, pot) that fills the existing tools' inputs, so users avoid parsing errors | tool-input mapping, tests | No cost |
| P4 | Per-user memory across sessions keyed by IAP email, on a managed store | new design, privacy review, store with a free tier whose price must be verified | Unverified; reject if any fixed charge |
| P5 | Scale-out: separate Anthropic workspace and key for hosting, per-user quotas, persistent counters, more than one instance | new design | Likely fixed charges; out of scope until the human lifts the rule |

## 13. Code scope and risk per increment (estimates; nothing written)

Build order H0 to H7 (A21). H1 calls the H7 verifier, so the two are developed together and H1 is not merged without it; each increment is small, each ships its tests, each leaves the default (local, `hosted` off) behaviour unchanged. QA owns TEST_PLAN.md rows.

| Inc | Content | Files and lines (est.) | Risk |
|---|---|---|---|
| H0 | A18 increment: `memory_backend: none`, `trace_sink: stdout`, `mcp: off`, bound `Tracer.records`, Dockerfile hosted env | per PROPOSAL section 5 about 85 lines, plus `trace.py` list bound (5) | Low: a missed None guard gives a 500; default path untouched |
| H1 | Hosted switch and identity plumbing: take the verified email from H7's verifier, unsigned-header must-match rule, 401 path, minimal `/health`, `user` in traces, CSRF header rule, `iap_audience` config. No token code. Build task: update `ALLOWED` in `tests/test_requirements.py` and pin `cryptography` in `requirements.txt` | `identity.py` about 40, `api.py` about 25, `config.py` about 12 | Medium: identity bug is a security bug; fail closed on any missing or malformed JWT |
| H2 | Server-issued sessions: `POST /session`, `Session.owner`, ownership check, 404 rules, `/session/end` rule, 503 when full | `api.py` about 40, `session.py` 2 | Medium: must keep local client-id mode intact; test both modes |
| H3 | `limits.py`: sliding window, non-blocking one-at-a-time, UTC daily budget, wired into handler and `Service.chat`, `Reply.cost_usd` recorded | `limits.py` about 60, `api.py` about 20, `config.py` about 6 | Medium: lock and counter races; one lock, injectable clock |
| H4 | `HOSTED_NOTICE` and `notice` field, README Hosted API section, DEPLOY_LOCAL pointer, hosted Dockerfile env (`PSA_HOSTED=1`, no `/data` volume) | about 15 lines code, docs | Low |
| H5 | Local container check with `PSA_LLM=mock` and a test identity header (build, run, flow, remove; no push, no cloud) | no product code | Low; D6 cleanup required |
| H6 | Web page: `GET /`, inline HTML and JS, CSP nonce, notice bar, new-session button | about 170 lines | Low to medium: XSS if a reply is inserted as HTML; tests below |
| H7 (in the MVP, A21 D-10) | ES256 verification of `x-goog-iap-jwt-assertion`: `alg`, `kid`, `iss`, `aud`, `exp`/`iat` with 30 s skew, JWK key cache with bounded refresh, fail closed | `jwt_verify.py` about 50 lines, one pinned dependency (`cryptography`) | Medium: dependency and key fetch; tests below need no network |

No prompt, tool, gate, golden-set or eval code changes, so answer quality and the eval gate are untouched and no live run is needed (D10, D12). The full existing suite (1237 passed at the last gate) must stay green. Total new product code about 400 lines plus tests; new dependencies: one, `cryptography` (D3, A21).

### 13.1 Increment status

- H1 + H7 (architect review, cycle 34): APPROVED against revision 3, no deviations. Mocked tests run: 68 passed (`test_hosted_h1.py`, `test_hosted_h0_qa.py`, `test_requirements.py`). H1 still accepts client-chosen session ids on hosted `/chat`; that is the design's split (server-issued sessions, `POST /session` and ownership are H2). Non-blocking follow-ups, to fold into H2 or the next touch: (a) `jwt_verify.py` `_key`: a malformed JWK with bad base64 raises `JwtError` (not caught by the per-key `except`), so the outer handler drops the whole fetched set; catch `JwtError` per key. (b) `exp`/`iat` accept NaN/Infinity (Python `json` allows them); reject non-finite values (only Google-signed tokens reach this check, so low risk). (c) `identity_mismatch` is traced outside the lock, so its record can carry another caller's `user` while that caller's question runs; pass the field explicitly or trace under the lock. (d) `iap_audience` is not format-checked; consider requiring the `/projects/` prefix at startup. (e) The first failed key fetch blocks a retry for 5 minutes (per design); the AT-4 rollout check will show it.
- H2 (developer, cycle 34): built with mocked tests (`tests/test_hosted_h2.py`, 29 tests): `POST /session` (201, `session_id`, separate `notice`), `Session.owner`, 404 rule for missing, expired and foreign ids on `/chat` and `/session/end`, 503 `busy` when the table is full, per-minute window (`limits.py`, `SlidingWindow`, shared by `/chat` and `/session`) and non-blocking one-at-a-time 429 `busy` with `Retry-After`. Follow-ups (a) to (d) of the H1 review are done (per-key `JwtError` catch, non-finite `exp`/`iat`, explicit `user` on `identity_mismatch`, `iap_audience` regex check at startup); `user` also on `/session/end`, `/memory` and on flushes of another user's expired session (traced as its owner). Notes: the 30-per-minute window and `busy` were pulled forward from H3 (the daily budget stays in H3); `HOSTED_NOTICE` lives in `api.py` (H4 adds README and web use); hosted `DELETE /memory` clears only the caller's sessions; the `on_mismatch` callback of `verified_email` now receives the verified email.
- H2 (architect review, cycle 34): APPROVED against revision 3 with two accepted deviations and non-blocking follow-ups. Mocked tests re-run by the architect: `test_hosted_h2.py` + `test_hosted_h1.py` 91 passed, no process left running. Checked: server-issued ids (`secrets.token_urlsafe(16)`, 128 bit) bound to the lowercased verified email; hosted `/chat` and `/session/end` share one 404 `session_not_found` constant for missing, expired and foreign ids, through one code path (`_owned`, same `_expire` work first), so no body difference and no meaningful timing difference; hosted `/chat` never creates sessions; the table never evicts in hosted mode (`_session` with LRU eviction is local-only); identity check precedes the limiter and the lock, so unauthenticated requests spend no window slot; every `user` trace write is either under the lock via `_as` (restored in `finally`) or passes `user` explicitly (`identity_mismatch`, `limit`), so no record carries another caller's email; a flush of an expired session is traced as its owner; `trace_id` goes only to the owner. Accepted deviations: (1) 503 `busy` for a full table carries `retry_after` 30 (`FULL_RETRY_S`; the design gave no value; a session frees only after a 3600 s idle expiry or an explicit end, so 30 s is a polling hint, not a prediction). (2) The 30-per-minute window (`limits.py`) was pulled forward from H3; H3 keeps the daily budget, the `Limiter` wiring of the budget and `Reply.cost_usd`, and must reuse `SlidingWindow` rather than replace it (section 6 still names a `Limiter` object; read that as `SlidingWindow` plus the budget counter). `end_session` also echoes `session_id` in `{"ended": true, ...}`: harmless, the caller's own id. Follow-ups, none blocking H2: (a) `POST /session`, `/session/end`, `GET`/`DELETE /memory` and `/health` take the service lock with blocking waits, so while a question runs (up to `question_timeout_s`, 60 s) they hang instead of answering 429 `busy`; the unauthenticated `/health` waiting behind a question can fail a Cloud Run probe. Fix in H3 or H4: make hosted `/health` lock-free (read-only fields) and give `create_session` and `/session/end` a short or non-blocking acquire with the same `busy`. (b) A `busy` rejection and a 404 both consume a window slot (the limiter runs first, per section 2 step 3); fine for 30 per minute, but H6 must honor `Retry-After` so the page does not spin on `busy`. (c) One user can fill the 50-slot table with 50 `POST /session` calls in under 2 minutes and block everyone for up to an hour; this is the accepted no-per-user-quota consequence (section 5.2), and the admin remedy is a restart; note it in the README ops section (H4). (d) Add a test that hosted `/chat` and `/session/end` 404 bodies are byte-identical for missing and foreign ids if `test_foreign_id_gets_the_same_404_as_a_nonexistent_id` compares only status and code. (e) Carry follow-ups (e) of the H1 review to AT-4.
- H3 (developer, cycle 35): built with mocked tests (`tests/test_hosted_h3.py`, 12 tests). `limits.py` gains `DailyBudget` (UTC-day cost counter on an injectable wall clock; a question is admitted while `used < limit`, `Reply.cost_usd` is added after the answer, so overshoot is at most one question; refusals and redirects add 0; the counter restarts on a new UTC day) next to the reused `SlidingWindow` (no new limiter). `Service` wires both in hosted mode: window, then budget (503 `service_budget_exceeded`, `Retry-After` seconds to the next UTC midnight, `limit` trace record, zero model calls), then the non-blocking lock. Config keys `rate_per_min` (`PSA_RATE_PER_MIN`, 30) and `global_daily_cost_usd` (`PSA_GLOBAL_DAILY_COST_USD`, 2.00) added to `config/default.yaml`; both must be positive. Architect follow-up (a) done: hosted `/health` is lock-free (tables check only), and hosted `POST /session` and `POST /session/end` use a non-blocking acquire with 429 `busy`, `Retry-After: 5`. Counters are in RAM and soft (section 6): they reset on restart, tested. Notes: `POST /session` and `/session/end` are not blocked by an exhausted budget (no model call); the budget check follows the window, so a budget 503 consumes a window slot like `busy` does (follow-up (b)); a 500 from an agent exception adds no cost (the cost is unknown). README ops notes left to H4 as the design says.
- H3 (architect review, cycle 35): APPROVED. Checked against section 6 and AC-42: `DailyBudget` admits while `used < limit` and adds `Reply.cost_usd` after the answer (overshoot at most one answer; the one-at-a-time lock makes this exact, since the admit check and the add are separated only by the single running question); `Reply.cost_usd` is also set on degraded replies (`agent.py` 364), so a cap-hit answer is still counted; UTC day is `epoch // 86400` on an injectable wall clock, rollover resets in `admit`, `add` and `used`; `Retry-After` is `ceil(next midnight - now)`, at least 1; `add` ignores zero, negative and non-finite costs; counters are RAM-only and soft, as section 6 says; 503 `service_budget_exceeded` makes zero model calls and writes a `limit` trace record; hosted `/health` is lock-free (follow-up (a) of the H2 review done); `POST /session` and `/session/end` acquire without waiting and return 429 `busy`; local mode has no budget or window (tested). Order is identity, window, budget, non-blocking lock, so unauthenticated requests spend nothing. Accepted deviations: (1) a budget 503 and a `busy` both consume a window slot (H2 follow-up (b), unchanged); (2) a 500 from an agent exception adds no cost, so a crash after real model calls is not counted (the cost is unknown; the Console workspace spend limit is the hard ceiling); (3) the budget check runs before the lock, so a request admitted at `used < limit` that then loses the lock race returns `busy` and costs nothing (correct). Tests: 12 mocked tests in `tests/test_hosted_h3.py` cover the limit, overshoot, rollover, restart reset, zero-cost refusals, config defaults and validation, local mode, and lock-free `/health` and non-blocking `/session` and `/session/end`. I did not re-run the suite; the two SIGINT e2e failures only when backgrounded are a harness artifact, not an H3 matter. Non-blocking follow-ups: (a) add a test that a 500 leaves `budget.used` unchanged (stated by the developer, not visible in the test names); (b) add a test that hosted `/session` and `/session/end` do not return 503 budget when the budget is exhausted (stated, check it is asserted); (c) the sliding window and budget are both in RAM, so with max instances 1 a scale-to-zero cycle resets the day's spend: README ops (H4) must say the Console spend limit is the real cap and set it below the monthly tolerance; (d) H6 must honor `Retry-After` on 503 `service_budget_exceeded` (up to 24 h) and show a clear message instead of retrying; (e) consider a `GET /health` hosted field for budget state only if H5 needs it (not now: status only is the rule).
- H4 (developer, cycle 37): README "Hosted API" and "Ops notes" sections (exact notice, separate `notice` field, IAP-email binding and 404, limits, 429 `busy`, 503 `service_budget_exceeded` with `Retry-After`, restart resets counters, Console spend limit is the real cap, `PSA_LIVE_PLAY_POLICY` as a new revision, session-table fill remedy), DEPLOY_LOCAL pointer; `HOSTED_NOTICE` and the `notice` field were already in H2; Dockerfile unchanged (hosted env is set on the service, `PSA_HOSTED` needs `PSA_IAP_AUDIENCE`). Tests: `tests/test_hosted_h4.py`.
- H4 (architect review, cycle 37): CHANGES-NEEDED, small. Conforms: notice text equals 7.1 (A21) byte for byte and is a separate `notice` field; limits 30/min, one at a time, 2.00 USD per UTC day, 429 `busy`/`rate_limited`, 503 `service_budget_exceeded` with `Retry-After`; IAP 401 and the single 404; live_play_policy as env var and new revision; 30-day retention with no deletion on request; Console spend limit named as the real cap; session-table fill remedy (H2 follow-up (c)); D2 numbers all come from this design or `config/default.yaml` (tested); D3/D5 clean (no code, one mocked test file, 5 passed). Required fixes, README only: (1) 7.2 item 3 asks for the notice at the top of the endpoint list and for the statement that the admin can read traces; README has the notice as the second bullet and never says the admin can read traces (add one sentence). (2) `test_readme_states_required_ops_facts` has a no-op `or needle.replace(...)` clause and the bare needles "404" and "IAP email" are weak; drop the clause and assert on the admin-reads-traces sentence. Accepted deviation: the README says `PSA_LIVE_PLAY_POLICY` is read at startup and revision change resets counters (true, stricter than 7.2). Architect applied one README doc fix: the test command is now `python -m pytest -q` (bare `pytest` fails at collection with `No module named tests` because `tests/` has no `__init__.py` and `test_cycle25_fixes.py` imports `from tests...`; `python -m` puts the project root on `sys.path`; pre-existing). Follow-up: `docs/DEPLOY_LOCAL.md` line 76 and `docs/TEST_PLAN.md` still use bare `.venv/bin/pytest`; developer to align, or add `pythonpath = ["."]` under `[tool.pytest.ini_options]` in `pyproject.toml` to fix it once.
- H4 (architect re-review, cycle 38): APPROVED. All four fixes verified: (1) the notice is the first bullet of the README Hosted API list, before Sessions, Limits and `/health`, and `test_notice_precedes_endpoint_list` asserts the order; (2) the README ops notes say the admin can read the traces, including question text and the account email, for 30 days, and `test_readme_says_admin_reads_traces` asserts the sentence on whitespace-normalized text; (3) the no-op `or needle.replace(...)` clause is gone and the weak needles are replaced by exact phrases (budget, window, 429 `busy`, 503 code, `Retry-After`, 404 rule), plus the exact-notice, README-design agreement and config-defaults tests; (4) the README test command is `python -m pytest -q`. `tests/test_hosted_h4.py` re-run alone: 7 passed (full suite left to QA). Non-blocking: the README line `There is no memory volume ...` is long and could be its own bullet; `docs/TEST_PLAN.md` line 19 still says bare `pytest` (line 20 and `DEPLOY_LOCAL.md` line 76 already use `python -m pytest`), so the earlier follow-up is satisfied for DEPLOY_LOCAL.
- H5 (developer, cycle 39): built, awaiting review. `scripts/container_check.py` (build, run hosted with `PSA_LLM=mock`, signed test identity token, session flow, remove container and image in `finally`; exit 2 if Docker is absent) and `tests/test_hosted_h5.py` (static Dockerfile checks and mocked cleanup tests always; the real container run only with `PSA_CONTAINER_CHECK=1`). No product code changed.
- H5 (architect review, cycle 39): reviewed - approved. Read-only review; I did not run Docker (the daemon has unrelated containers) and I re-ran only `tests/test_hosted_h5.py` (9 passed, 1 skipped: the real run needs `PSA_CONTAINER_CHECK=1`). Conforms: no key or `.env` in the image (the Dockerfile has no `COPY . .`, only named dirs; `.dockerignore` excludes `.env`, `.env.*`, `.venv`, `data/memory`, `data/traces`, `tests`); `USER psa` (uid 10001); `docker run` passes only `PSA_LLM=mock`, `PSA_HOSTED=1`, `PSA_IAP_AUDIENCE`, `PYTHONPATH`, and no `ANTHROPIC_*`; port bound to 127.0.0.1; `finally` removes container, image (unless `--keep-image`) and temp dir, with mocked tests for both failure paths; no push and no cloud call; exit 2 if Docker is absent. D-10/ADR-30: the test signs a real ES256 token and the product verifier checks it, so the signed-JWT path is exercised (AC-46 wording "test identity header" is stale; a signed token is correct). Test-only override cannot leak: `sitecustomize.py` and `keys.json` live in a host temp dir mounted read-only at `/psa_test`, outside the image and outside `/app`; the product has no hook for it; the patched `__defaults__` order matches `JwtVerifier.__init__(audience, fetch, clock)` and a test runs the same code against the real class. Design gap (no keys-URL override): ACCEPTED. A product env var that redirects the trust root would be a production attack surface for a test convenience; the mount approach leaves the image identical to what ships. Cost: the real `fetch_iap_keys` network path is not exercised here (covered by H7 mocked tests; AT-4 covers it live at rollout). Non-blocking follow-ups for the developer: (a) assert the runtime user with `docker inspect -f {{.Config.User}}` equals `psa`, and check `ANTHROPIC` as a prefix, not only `ANTHROPIC_API_KEY`; (b) return non-zero when the post-run cleanup finds a leftover container (it only prints today; the pytest wrapper does assert it); (c) add a static test that the Dockerfile contains neither `sitecustomize` nor `psa_test`; (d) note that untagged build-stage layers stay in the Docker cache after `rmi`.
- H5 follow-ups and H6 (developer, cycle 40): H5 (a) to (c) done in `scripts/container_check.py` and `tests/test_hosted_h5.py` (runtime user checked with `docker inspect`, any `ANTHROPIC*` variable fails, exit 3 when a container is left over, static test that the Dockerfile has no `sitecustomize` or `psa_test`); (d) is a note only. H3 follow-ups (a) and (b) were already tests (`test_agent_exception_500_leaves_budget_unchanged`, `test_session_and_session_end_still_work_when_budget_exhausted`); (d) is met by H6. H6: `src/poker_assistant/web.py` (page, CSP) and `GET /` in `api.py`, hosted only (local mode stays 404) and behind the same identity check (401 without it); tests in `tests/test_hosted_h6.py`. Awaiting architect review.
- H5 follow-ups and H6 (architect review, cycle 40): APPROVED, no blocking items. Read-only review; I re-ran `tests/test_hosted_h6.py` and `tests/test_hosted_h5.py` only (24 passed, 1 skipped: the real container run needs `PSA_CONTAINER_CHECK=1`); no Docker, no server left running, no live eval. H6 conforms: `web.py` imports only `html` and `secrets` (stdlib, no new dependency, `requirements.txt` untouched); no login, token or cookie code (the page sends `credentials: same-origin` only); `GET /` is hosted-only (local 404) and runs `service.authenticate` first, so no identity gives the one 401 body and never the page (`api.py` `_send_page`, `_handle`); CSP is exactly the 12.1 string with a fresh `secrets.token_urlsafe(16)` nonce per response, one nonced style and one nonced script, no inline style attributes, no external URL, `nosniff` and `no-store` set; notice bar is server-rendered with `html.escape` from `HOSTED_NOTICE` (equal to 7.1, tested), sticky at the top, before the log and the input, refreshed from the separate `notice` field via `textContent`, never part of a reply; all dynamic text goes through `textContent` (static test bans `innerHTML`, `eval`, storage APIs, external URLs); POSTs carry `Content-Type: application/json` and `X-PSA-Client: web` (5.4; the 400 rule itself is tested in H1/H2); 404 clears the session and points at New session; 429 and 503 show the `Retry-After` time and pause sending with no automatic retry and a single `fetch` call site; `redirect: "manual"` plus the `opaqueredirect` and non-JSON branches cover an expired IAP session (risk 9); the textarea `maxlength` equals `MAX_MESSAGE_CHARS` (4000). H5 follow-ups (a) to (c) verified in the diff and tests (runtime user from `docker inspect` equals `psa`, any `ANTHROPIC*` variable fails, exit 3 on a leftover container, `rc` kept through `finally`, static Dockerfile test); (d) stays a note. Architect doc fix: AC-46 said "a test identity header"; it now says a locally signed ES256 token (the stale wording noted in the H5 review). Non-blocking follow-ups: (1) Enter in the textarea sends even during IME composition; add `ev.isComposing` to the keydown guard. (2) `HEAD /` is not served (only `GET`); harmless behind IAP, ignore unless a probe needs it. (3) The H6 test checks the JS statically only (no browser, per the test plan); the first real browser run is AT-3/AT-4 at rollout, so the human should open the page once at that step and confirm the notice bar and a reply render. (4) README says the page keeps no transcript in browser storage; the static test covers it, fine. (5) `docs/TEST_PLAN.md` line 19 bare `pytest` is still open from H4.
- H0-H7 final conformance review (cycle 41): APPROVED. Read-only on product code; full mocked suite re-run by the architect (`env -u ANTHROPIC_API_KEY HOME=<tmp> PSA_LLM=mock pytest -q`): 1402 passed, 1 skipped (the real container run, `PSA_CONTAINER_CHECK=1` only; `needs_node` skips are not hit on this machine), no leftover process, no Docker, no cloud, no live eval. Last diffs verified: (1) `web.py` Enter-to-send now also requires `!ev.isComposing` (IME composition no longer submits), a one-token change in the inline JS, no CSP or XSS surface change, guarded by `test_enter_to_send_ignores_ime_composition`; (2) e2e SIGINT hardening is test-only (`gone()` wait 5 s to 30 s, a `/health` readiness poll before SIGINT in the API test, 0.5 s settle before SIGINT in the CLI test), no product code and no weaker assertion (exit 130 and no leftover pids still asserted); (3) TEST_PLAN only adds `-q` to the runner line. Residual-gap check, sections 3-9/12/14 against code: identity is fail-closed (`api.py:53` one `UNAUTHENTICATED` body, `service.authenticate` before every hosted route including `GET /`, `identity_mismatch` traced at `api.py:152`, unsigned header never a source); ownership 404 is one constant (`api.py:54`) for missing, expired and foreign ids; limits (30/min window, one-at-a-time 429, UTC daily 2.00 USD, 503) are in `limits.py` and covered by `test_hosted_h2/h3`; `HOSTED_NOTICE` (`api.py:46`) is exact-string tested, appears in `POST /session`, the page bar and the README, never in `reply`; Dockerfile sets `PSA_MEMORY_BACKEND=none` and `PSA_TRACE_SINK=stdout`, with `none` handled in `memory.py:434` and the CLI; `PSA_LIVE_PLAY_POLICY` is a plain env override (`config.py:165`, validated); `requirements.txt` pins `cryptography==51.0.1` and `ALLOWED` in `tests/test_requirements.py` includes it (no other new dependency; `web.py` is stdlib only). Non-blocking notes: (a) section 13 H4 row says the Dockerfile env carries `PSA_HOSTED=1`, but the Dockerfile does not set it (the image defaults to local mode; H5 and rollout step 5 pass `PSA_HOSTED=1` and `PSA_IAP_AUDIENCE` at run time). Accepted as safer (an image that is run by mistake never trusts a header), but the rollout step 5 deploy command MUST carry `PSA_HOSTED=1`, `PSA_IAP_AUDIENCE`, `PSA_LLM=live`; the human checks `GET /` returns 401 unauthenticated (not the local 404) after deploy, which is AT-4. (b) The plan line "no `skip` other than `needs_node`" (TEST_PLAN conventions) does not mention the `PSA_CONTAINER_CHECK` skip in `test_hosted_h5.py:121`; QA should word it as an opt-in gate. No changes-needed items. Human-only rollout steps (cannot be tested offline, section 14): all of AT-1 (lock-down policy and `Iap Enabled: true`), AT-2 (anonymous request to `run.app`), AT-3 (second real Gmail account, add/remove delay), AT-4 (go/no-go: signed JWT reaches the container, verified with the deployed `aud`, trace `user` equals the email), AT-5 (`_Default` `retentionDays: 30`, notice visible) and AT-6 (one real question, cost line vs Cloud Logging vs Anthropic usage, no fixed-charge line on the billing page). None of AT-1..AT-6 remains for the developer or QA. The optional local container run (`PSA_CONTAINER_CHECK=1`) is the only H5 piece left, human-triggered, needs Docker.

## 14. Test plan (mocked: no network, no key, no node, no cloud)

Unit (clock injected, `ScriptedLLM` or `MockPolicyLLM`):
- U-identity: JWTs signed with a locally generated EC P-256 key (test key injected as the key cache, no network): valid -> user is the lowercased `email` claim; bad signature, wrong `aud`, wrong `iss`, expired, `iat` in the future, missing JWT header, `alg` other than ES256 (including `none`), unknown `kid` with key fetch failing, missing or malformed `email` claim -> 401 with identical body and zero model calls (`ScriptedLLM.calls`); unsigned email header alone (no JWT) -> 401; unsigned header present and different from the verified email -> 401 and `identity_mismatch` traced; header matching (prefix `accounts.google.com:`, case-insensitive) -> accepted; key cache: refresh bounded (a burst of unknown-`kid` tokens causes at most one fetch, fake fetcher counts calls); `/health` open and minimal; hosted off ignores the headers.
- U-owner: A creates a session; B `chat` with A's id gets 404 `session_not_found` with a body identical to a nonexistent id; B `/session/end` on A's id gets the same 404 and A's session still works; email case differences map to one user; hosted `chat` with an unknown client-chosen id gets 404 and creates nothing; a full table gives 503 and evicts nothing; local mode still accepts client ids (regression).
- U-limits: 30 per minute window with a fake clock (30 pass, the 31st gets 429 and `Retry-After`, passes after the window); one at a time with two threads gives 429 `busy` without waiting; daily budget with `ScriptedLLM` reporting cost (admit until used >= 2.00, then 503 `service_budget_exceeded`, zero further model calls), resets at UTC midnight on the fake clock; refusals cost 0; restart simulation (new `Service`) resets counters (documents section 6).
- U-notice: `POST /session` response `notice` equals `HOSTED_NOTICE` exactly and the field appears only there; the reply text and gate output are unchanged; the README Hosted API section contains the same string and the sentence mentions the account email (static check).
- U-web: `GET /` returns 200 `text/html`, contains the notice in the top fixed element, CSP header present with a fresh nonce per response, no `http://` or `https://` URL other than relative ones, no `innerHTML`, no `eval`; POST without JSON content type or without `X-PSA-Client` gets 400; reply containing `<script>` is shown as text (static check of the JS code path, plus a headless-free string test).
- U-memory-none: AC-18b, AC-38, AC-39 as in PROPOSAL section 6 (U-1..U-3, IT-A..IT-C).
- U-stdout: AC-45: one valid JSON line per record on stdout, `user` present, redaction applied, no key, cookie or Authorization value in stdout or stderr after a full flow (capture both streams), `Tracer.records` bounded.
Integration (handler on port 0): full flow `POST /session` -> `/chat` x2 -> `/session/end` with a test identity header; 401 and 404 paths over real HTTP; request log lines contain no header values.
E2E (subprocess, mock LLM, `timeout=`): `serve` with `PSA_HOSTED=1`, ephemeral port, started and stopped within the test; container check H5 with docker, container removed afterwards.
Regression: AC-16, AC-17, AC-18, AC-19 on the default backend; the full suite (1237 passed at the last gate) stays green; mocked eval as a harness check only.
Not testable offline (human, rollout): AT-1 to AT-6 in section 11.1.

## 15. Hosted sign-off gate (H-D7: approved after changes, A21)

The human approved this document (revision 3) after changes in answer A21. Implementation of H0 to H7 may start. Constraints that remain:
- no GCP project, billing account, OAuth client, secret, registry or other cloud resource is created or touched until the human starts the rollout (D5); the mocked suite is the only test activity before that;
- PRD.md and DESIGN.md receive only the one-line pointer (section 11.2), nothing else;
- no live eval is run for this work (D10, D12);
- any change to sections 3 to 9 is made here first (new ADR), not in code.

Approval checklist (all items accepted by A21):
- [x] IAP direct on Cloud Run with the one-time console setup and custom OAuth client (ADR-24, 3.2); External consent screen (D-11).
- [x] Lock-down procedure and AT-1, AT-2 (3.4).
- [x] Identity by verified JWT, H7 in the MVP, `cryptography` dependency (ADR-30, D-10).
- [x] Service-wide limits and reset-on-restart consequence (section 6).
- [x] Shared Anthropic workspace and its four consequences (8.2).
- [x] Notice wording and placement (7.1, 7.2).
- [x] Live-play switch by env var and new revision (section 9).
- [x] 30-day retention in `_Default`, retention-only deletion, email included (7.4).
- [x] Cost section: zero fixed charges, verified prices; open risks accepted as listed in the status header.
- [x] Web page MVP (12.1) and increments H0 to H7; P1-P5 are proposals only, nothing planned (D-12).

## 16. Risks and decisions

Decisions superseded or closed by A20: D-1 (auth) superseded by IAP; D-2 (user list) dropped; D-3 (org policy) dropped; D-4 (limits) replaced by service-wide limits; D-5 (resets) accepted; D-6 (notice delivery) decided; D-7 (live-play switch) confirmed; D-8 (retention) confirmed; D-9 (workspace limit amount) decided as shared workspace under the existing limit.

Decided by A21 (moved out of the open questions):
- D-10 JWT signature verification: verified in the MVP; H7 is part of the build order; one new pinned dependency `cryptography` (D3). Unsigned email header is not a fallback (3.5, ADR-30). Risk 2 is now a go/no-go check (AT-4), not an open question.
- D-11 External consent screen accepted; AT-3 uses a real second Gmail account (risk 3 stays as a rollout check).
- D-12 Expansion proposals P1-P5 remain proposals only; nothing is planned.
- D-13 Proceed to implementation: approved (section 15).

Open questions: none. Accepted open risks (A21): Cloud Billing budget alert pricing unread (AT-6 billing page check covers it); IAP GA date cited from the Cloud Run release notes (S2).

Risks:
1. Lock-down drift: an accidental `allUsers` invoker grant would let anyone reach the container. Identity is signature-verified, so they cannot forge a user and get 401 without a model call. Mitigation: AT-1, recorded policy snapshot, verified JWT (H7), service-wide limits, workspace limit.
2. Direct-IAP identity delivery (decided by A21 as a go/no-go check): the pages read do not state which headers the container receives with IAP directly on Cloud Run. AT-4 checks that the signed `x-goog-iap-jwt-assertion` reaches the container and verifies with the deployed `aud`. If no identity reaches the container, hosting stops and returns to the human; no load balancer (cost rule).
3. Consent screen with External audience: whether a personal-account project's consent screen is in "Testing" or "In production" status, any unverified-app warning, any test-user limit or token lifetime, and whether a Gmail user outside the project can sign in without extra steps were not found in the pages read (S5 mentions Google verification for custom branding). Accepted (D-11); AT-3 checks it with a real second Gmail account. If "Testing" status restricts outside users, add them as test users or publish the app; the outcome is recorded in TEST_PLAN at rollout.
4. Charge for IAP customization: S3 lists "to customize IAP" as a paid Chrome Enterprise Premium capability. The setup in 3.2 appears not to be it (S1, S6 describe it as standard, no charge mentioned), but the boundary is not defined in the pages read. Check that the console shows no purchase step; the billing page after AT-6 is the proof.
5. Access-list removal delay unmeasured (AT-3).
6. Counters reset on restart; budgets are soft; shared workspace can be exhausted by either use (8.2).
7. Single lock: one slow question blocks the group up to 60 s; mitigated by `busy` 429 and the small group.
8. Traces hold question text and email for 30 days, readable by the admin; Google's own request and audit logs may also hold the email and are not governed by this design (not retrieved). Per-entry deletion is not provided.
9. IAP session expiry and cookie behaviour not documented in the pages read; the page shows a generic "reload and sign in" message for non-JSON replies. SameSite is unverified, hence the custom-header defence (5.4).
10. Scripts and curl cannot call the API without extra IAP programmatic setup (3.3); out of scope.
11. Prices: all verified on official pages on 2026-12-08 (10.1, none unreadable); unverified items are Cloud Billing budget alert cost, Cloud Monitoring, networking beyond the free GiB, and Google's removal propagation time. They do not add a fixed charge as far as the pages read show.
12. Live-play `warn` on a group service puts the "study tool, not for live play" responsibility on users; the admin can switch to `refuse` (section 9).
13. Scope is a small group with one instance; more users or per-user memory needs a different design (P4, P5), not an extension of this one.

## 17. Rollout (paper; every step a human decision point; none executed)

1. Human approval is recorded (A21, section 15). The human starts the rollout only after H0 to H7 pass the mocked suite and H5.
2. Developer builds H0 to H7; QA runs the mocked suite and H5; architect reviews each increment against this document.
3. Human creates a GCP project with a billing budget (alerts), enables Cloud Run, Artifact Registry, Secret Manager, Cloud Logging and the IAP API.
4. Store the existing Anthropic key in Secret Manager (never in chat or files).
5. Push the image (human action) to Artifact Registry, record the digest. Deploy with `--no-allow-unauthenticated --iap`, `--max-instances=1`, `--min-instances=0`, small concurrency, 1 vCPU, 512 Mi, timeout above 60 s, key as pinned env secret, env `PSA_HOSTED=1`, `PSA_MEMORY_BACKEND=none`, `PSA_TRACE_SINK=stdout`, `PSA_HOST=0.0.0.0`, `PSA_PORT` matching the platform (all flags verified against `gcloud run deploy --help` on the day). First enablement of IAP through the console (3.2).
6. Grant the invoker role to the IAP service agent only; run AT-1 and AT-2.
7. Add users to the IAP access list; run AT-3 and AT-4 with two real accounts; confirm the retention (AT-5); one real question (AT-6).
8. Tell users the URL and show the notice. No uptime check (cannot pass IAP); watch the billing page and budget alerts.
Rollback: Cloud Run revisions, `update-traffic` to the previous revision. Emergency stop: remove all principals from the IAP access list (no redeploy), or set max instances to 0 or delete the service; revoke the Anthropic key (stops the eval as well, 8.2). Teardown: delete service, image, secret, OAuth client; check the billing page. Nothing durable to clean (no memory data).
