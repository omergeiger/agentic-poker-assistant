# Cloud deployment plan (iteration 2, paper only)

Status: draft for architect review and human decision (cycle 29). Per D5 nothing in this plan has been executed: no cloud
account, no cloud resource, no push, no spend. The only thing built is the container image on the developer's own Mac
(see "Local container check"), and it was removed afterwards. Prices below are approximate list prices recalled from
public pricing pages and must be re-checked on the day the human picks a target; treat them as order-of-magnitude.

> **Cycle 32 pointer (human A20):** the hosted multi-user design is `DESIGN_HOSTED.md` (revision 3, approved by A21; identity is the signature-verified IAP JWT) and it wins wherever it differs from this
> baseline. It replaces app-level tokens with Identity-Aware Proxy enabled directly on Cloud Run (no load balancer), sets a zero-fixed-monthly-cost
> rule, makes the hosted service share the existing Anthropic workspace and key with the live eval, and keeps traces 30 days in the default Cloud Logging bucket.
> Conflicts with this file: section 3 (Fly.io recommendation), section 4 (separate key), section 8 (authentication, rate limiting at a proxy, `refuse` for shared services),
> section 9 layer 1 (dedicated workspace), section 10 (prices and Fly.io totals), section 13 (app bearer token item). Read those as superseded for the hosted service.
>
> **Price status (retrieved 2026-12-08):** every price in sections 3, 9 and 10 below was written from memory in cycle 29 and is **unverified - not retrieved**; do not rely on any of them.
> Verified prices for Cloud Run, IAP, Secret Manager, Cloud Logging and Artifact Registry, each with URL and retrieval date, are in `DESIGN_HOSTED.md` section 10.
> Fly.io and AWS figures were not re-checked at all.

> **Cycle 30 update (human A18, pending approval):** the recommendation in section 3 (Fly.io, chosen because of the single-writer
> file memory) and the persistence discussion in section 5 are under review. `PROPOSAL_MEMORY_AND_CLOUD.md` proposes running the hosted
> service with `memory_backend: none` on Google Cloud Run (stateless, IAM-required invocation, max instances 1, traces to Cloud Logging
> with 30-day retention), which removes the volume and user-separation needs; it contains the replacement Cloud Run section
> (rollout, auth, costs), the Fly.io re-evaluation and the answers the human can choose from. Until the human decides, this document is
> the cycle 29 baseline. Two facts in sections 1 and 2 stay true either way: the image currently sets `PSA_MEMORY_BACKEND=file`, and
> traces are written to files only (no stdout sink yet).

## 1. What is being deployed

One stateless-ish Python process (`python -m poker_assistant serve`, stdlib `ThreadingHTTPServer`) with these properties
that drive every choice below:

| Property | Value | Consequence |
|---|---|---|
| Entry point | `serve` on `PSA_HOST`/`PSA_PORT`, routes `/health`, `/chat`, `/memory`, `/session/end` | HTTP health check available |
| State | sessions in process memory (TTL 3600 s); post-session memory in one JSONL file (`PSA_MEMORY_FILE`) | one writer, needs a volume if memory must survive restarts |
| Concurrency | one agent behind one lock; requests are serialized (API design 4.10) | scale up, not out: one instance per user or per small group |
| Tables, concepts, native helper | read-only, baked into the image (about 330 MB image, C helper compiled in the build stage) | no build step at deploy time |
| Outbound | HTTPS to the Anthropic API only | no inbound dependencies, no database |
| Authentication | none built in. `/memory` and `DELETE /memory` are open to whoever can reach the port | a public URL MUST sit behind platform auth, a private network or an auth proxy (see 8) |

The Memory MCP server (node, stdio) is optional. The image sets `PSA_MEMORY_BACKEND=file`, which is the documented
fallback, to avoid shipping node. `/health` then reports `"mcp": "down"`, which is expected, not a fault. If MCP-backed
memory is wanted in the cloud, add a node stage and `npm ci --prefix mcp` and unset the override; the plan assumes it
is not needed.

## 2. Container image

`Dockerfile` and `.dockerignore` in the project root.

- Two stages: a build stage with gcc compiles `equity_core` and installs the pinned runtime requirements (pytest excluded)
  into `/opt/venv`; the runtime stage is `python:3.13-slim` (requires-python is 3.11 or newer) with no compiler.
- Non-root: user `psa`, uid 10001, no login shell. Only `/data` (memory file, traces) is writable.
- No secrets: `ANTHROPIC_API_KEY` is not declared, copied or passed as a build arg. `.dockerignore` excludes `.env`,
  `.env.*`, `.venv`, `.git`, `tests`, `docs`, memory, traces and the eval spend ledger.
- Configurable at run time: `PSA_PORT` (default 8787), `PSA_MODEL`, `PSA_LIVE_PLAY_POLICY`, `PSA_LLM`, `PSA_COST_CAP`,
  `PSA_LOG_LEVEL`, `PSA_MEMORY_FILE`. Everything else stays in `config/default.yaml`, the only place a model id lives (D8).
- Health check: `GET /health` through the Python stdlib every 30 s (no curl in the image). Platforms with their own HTTP
  check should point at `/health` and expect 200.
- Platforms inject their own port (Cloud Run `PORT`, App Runner configured port). Map it with `PSA_PORT=$PORT` in the
  platform setting, or set the platform's container port to 8787.

## 3. Target options compared

Three realistic targets for one small always-on or scale-to-zero container.

| | Fly.io (Machines) | Google Cloud Run | AWS App Runner (ECS Fargate as the heavier alternative) |
|---|---|---|---|
| Fit | Small VMs, built-in volumes, simple CLI | Request-driven containers, scale to zero | Managed container service, simplest on AWS |
| Persistent volume for the memory file | Yes: Fly Volume mounted at `/data` (single machine, single region, snapshots) | Weak: needs a GCS FUSE mount or Filestore; or accept ephemeral memory; or move memory to a managed store | None on App Runner; Fargate can mount EFS. Ephemeral otherwise |
| Scale to zero | Yes (auto stop/start machines) | Yes, with cold start of a few seconds | App Runner pauses only by manual action; always keeps one provisioned instance |
| Secret store | `fly secrets set` (encrypted, injected as env at boot) | Secret Manager, mounted as env var per revision | Secrets Manager or SSM Parameter Store referenced by the service |
| Built-in spend cap | No hard cap. Budget alerts only; a machine count limit and a prepaid balance help | No hard cap. Budget alerts, plus `max-instances` and a concurrency cap; billing can be disabled by script on alert | No hard cap. AWS Budgets alerts and actions; `MaxSize` limits instances |
| Always-on cost for 1 small instance (about 0.5 to 1 vCPU, 512 MB to 1 GB), approx per month | about 4 to 8 USD, plus about 0.15 USD per GB for a volume | about 0 to 3 USD scale-to-zero at personal usage; about 15 to 25 USD with `min-instances=1` | about 10 to 25 USD (provisioned memory is billed while idle) |
| Public HTTPS and certificates | Yes, automatic | Yes, automatic | Yes, automatic |
| Built-in auth in front | No (put an auth proxy or use private networking via WireGuard) | Yes: IAM-required invocations or Identity-Aware Proxy | No (use WAF, Cognito via ALB on Fargate, or a proxy) |
| Ops effort for one person | Low | Low | Low (App Runner) / Medium (ECS) |
| Weak point for this app | No native auth; no hard cap | Memory persistence is awkward | Cost floor, no volume |

### Tradeoffs in plain terms

- The app's only durable state is a small JSONL file and its sessions are in memory with a single lock. That favours a
  single long-lived instance with a disk (Fly) over request-oriented, disposable instances (Cloud Run, App Runner).
- Cloud Run wins on cost at low usage and on built-in access control (IAM-required invocation means no unauthenticated
  public endpoint), but memory would reset on every instance recycle unless persistence is added (see 5).
- App Runner is the least attractive: highest idle cost, no volume, and no auth layer, for no feature this app needs.
  ECS on Fargate with EFS fixes persistence but adds VPC, load balancer and IAM work out of proportion to the app.

### Recommendation

Recommended: **Fly.io** with one machine, one volume at `/data`, auto-stop enabled, deployed from the same Dockerfile, fronted by
an auth layer (a shared bearer token checked by a small reverse proxy sidecar, or Fly private networking with the
caller on the same WireGuard network). It is the cheapest option that keeps the file-based memory durable with no code change.

Runner-up: **Google Cloud Run** with IAM-required invocation, if the human prefers built-in authentication and
scale-to-zero over durable file memory, or if the memory store is first moved to a managed service (a small Firestore
collection or a Cloud Storage object, a code change for iteration 2 and out of scope here).

The human chooses; nothing is created until they do.

## 4. Secrets and API key handling (D4, D9)

- The Anthropic key lives only in the platform secret store (Fly secrets, Secret Manager, or Secrets Manager) and is
  injected into the container as the environment variable `ANTHROPIC_API_KEY` at start. The app already reads the
  environment first (`secrets.load_api_key`), keeps the key in memory, passes it explicitly to the Anthropic client, and
  never writes it to `os.environ`, a file, a log or a trace.
- The key is never an image layer, a Dockerfile `ENV` or `ARG`, a CI variable echoed in logs, or a file in the repo.
  `.dockerignore` and `.gitignore` exclude `.env`. The secret scan (section 11) is a pre-push gate.
- Baseline advice was a key created for this service only so it can be rotated or revoked independently. For the hosted service the human chose (A20) to share the existing workspace and key with the live eval for the small-group phase; consequences in `DESIGN_HOSTED.md` section 8.2. Rotation: create new key, update the platform secret, restart or redeploy, revoke old key.
- Grant the runtime identity read access to this one secret only (Cloud Run service account with
  `secretmanager.secretAccessor` on that secret; an App Runner instance role scoped to one secret ARN; on Fly only the
  app has the secret).
- The deploying human or CI authenticates to the cloud with short-lived or scoped credentials; no long-lived cloud
  keys are added to the repository.

## 5. Persistence of the memory store

| Option | When | Notes |
|---|---|---|
| Platform volume at `/data` (Fly Volume, or EFS on Fargate) | Default recommendation | Zero code change. One writer: run exactly one instance (`max machines = 1`). Daily volume snapshot is enough; the file is small and rebuildable by the user |
| Ephemeral disk, memory resets on restart | Acceptable for a demo | Matches the documented behaviour that memory is a convenience, not a record. Say so in the user-facing note |
| Managed store (Firestore, DynamoDB, S3 object) | Only if Cloud Run or multi-instance is chosen | Needs a new `MemoryStore` backend behind the existing `PSA_MEMORY_BACKEND` seam; estimated one increment plus tests |

Wipe on request: `DELETE /memory` (or deleting the volume file). A public service must also state a retention rule;
proposed default is 90 days, enforced by a periodic wipe or by TTL in a managed store.
Traces (`/data/traces`, JSONL) contain question text; keep them on the volume with the same retention, or set
`PSA_TRACE_DIR` to a path that is not mounted so they vanish on restart.

## 6. Observability

- Logs: stdout/stderr, collected by the platform (`fly logs`, Cloud Logging, CloudWatch). `PSA_LOG_LEVEL` controls
  verbosity. The app never logs the key or a stack trace to clients.
- Health: `/health` returns `status` (`ok` or `degraded`), `tables`, `llm` (`ok`, `no_key`, `mock`), `model` and `version`.
  Alert on non-200, on `status != ok` and on `llm == no_key`.
- Per-question trace JSONL (existing `trace.py`): per-step tokens and cost. Ship to platform logs by tailing, or
  summarize daily into a cost line.
- Cost telemetry: the per-question cost (cap `cost_cap_usd` 0.08) is traced; add a daily rollup and compare it with the
  Anthropic console usage page weekly.
- Uptime: one external HTTP check on `/health` (platform native or a free external monitor) with email alert.
- Not planned for iteration 2: distributed tracing, metrics stack, dashboards.

## 7. Scaling

- One instance serves one agent with a global lock; each question takes seconds, dominated by the Anthropic call.
  Throughput is roughly 10 to 30 questions per minute per instance; plenty for a personal or small-group tool.
- Vertical first: 512 MB to 1 GB RAM and 0.5 to 1 vCPU are enough (tables are about 2 MB; the equity helper is short and CPU-bound).
- Horizontal scaling is not safe as-is: sessions are in process memory and the JSONL file has a single writer. To scale out,
  first move sessions to sticky routing by `session_id` or to a shared store, and memory to a managed store (see 5).
  That is a separate design increment and not part of iteration 2's minimum.
- Cap concurrency at the platform (max instances 1, request concurrency small) both for correctness and for cost.

## 8. Public exposure and live_play_policy

- Bind address: DESIGN 4.10 defaults to localhost only; the image sets `PSA_HOST=0.0.0.0` so the platform can route to it.
  This is deliberate and is why the auth layer below is mandatory. Locally, publish with `-p 127.0.0.1:8787:8787`.
- Authentication: add before any public URL exists. Minimum: platform IAP on Cloud Run (A20; `DESIGN_HOSTED.md` section 3), or a bearer token checked at a reverse proxy, or private networking only. Without it anyone can spend the Anthropic budget and read or wipe `/memory`.
- Rate limiting at the proxy or platform (for example 30 requests per minute per client) as the first line before the spend caps in section 9.
- `live_play_policy`: the code default is `warn` (a live-play question is answered and the reply ends with the fixed
  study-advisor warning). For a personal service behind auth, `warn` is fine. **For any public or shared service, set
  `PSA_LIVE_PLAY_POLICY=refuse`**, which returns the canned refusal with no model call (D1 behaviour, and cheaper). Set it
  in the platform's non-secret env settings, not in the image, so it is visible and changeable per environment. The
  eval harness always forces `refuse`, so changing the deployed value never alters eval results.
- Response bodies carry no stack traces or key material (existing guarantee, covered by the API tests).

## 9. Spend cap (platform and Anthropic side)

Four layers; the cloud platforms do not offer a hard cap, so the Anthropic-side limit (layer 1) is the real ceiling.

1. **Anthropic workspace spend limit (hard).** Baseline: a dedicated workspace for this service (hosted: shared with the live eval by A20 decision, see `DESIGN_HOSTED.md` 8.2). Set a monthly spend limit (suggested 10 USD to start) and, if desired, a
   per-key rate limit. When the limit is reached the API refuses calls; the app answers with its normal error and
   `/health` is unaffected. This bounds the largest cost item whatever else happens.
2. **App-side limits (already built).** `cost_cap_usd` 0.08 per question, input and output token totals per question,
   `max_steps` 8, `question_timeout_s` 60. Lower `PSA_COST_CAP` for a public service.
3. **Platform limits.** Max instances 1, small CPU and memory, request concurrency small, platform budget alert at 50,
   80 and 100 percent of the monthly cloud budget (Fly spending alerts, GCP Budgets with a Pub/Sub action that disables billing or scales the
   service to zero, AWS Budgets action). These are alerts and kill switches, not hard caps, so check them monthly.
4. **Human routine.** Review the Anthropic console usage page weekly during the first month.

## 10. Cost estimate

Assumptions: one small instance; personal or small-group use. Measured model cost: live eval run 7 was 54 asks for 0.5389 USD,
about 0.01 USD per question; the per-question cap is 0.08 USD, which gives the worst case.

| Line | Low use (300 questions/month) | Moderate (3,000 questions/month) | Worst case at the cap (3,000 x 0.08) |
|---|---|---|---|
| Anthropic API (typical 0.01 per question) | about 3 USD | about 30 USD | 240 USD (never reached: the workspace limit stops it) |
| Fly.io machine and 1 GB volume | about 5 to 8 USD | about 5 to 8 USD | same |
| Cloud Run, scale to zero | about 0 to 3 USD | about 3 to 8 USD | same |
| Auth proxy, logs, domain | 0 to 2 USD | 0 to 2 USD | same |
| **Total, recommended (Fly.io)** | **about 8 to 13 USD/month** | **about 35 to 40 USD/month** | **bounded by the workspace limit, e.g. 10 USD + cloud** |

The model dominates cost once usage grows; the hosting choice matters most at low usage. With a 10 USD workspace
limit the maximum monthly bill is about 10 USD for the API plus the hosting line, about 15 to 20 USD in total.

## 11. Rollout and rollback

Rollout (each step is a human decision point; none has been executed):

1. Human chooses the target, creates the account and a billing budget alert (5 minutes).
2. Create the Anthropic workspace, spend limit and service key; store the key in the platform secret store, never in chat or files.
3. Re-run the pre-flight locally: `scripts/smoke_test.py`, the mocked eval, the secret scan, `docker build` then run with `PSA_LLM=mock` and check `/health`.
4. Create the app with max one instance, volume at `/data`, env: `PSA_LIVE_PLAY_POLICY=refuse` (public) or `warn` (private),
   `PSA_PORT` matching the platform, the secret bound as `ANTHROPIC_API_KEY`.
5. Put authentication and rate limiting in front. Do not expose the raw port.
6. Deploy the image from a local build or CI (registry push is the human's action). Check `/health` shows `llm: ok`.
7. Send one real question; confirm the reply format, the trace and the cost line; compare with the console usage.
8. Add uptime check and alerts; record the deployed image digest.

Rollback:

- Keep the previous image tag; redeploy it (Fly `releases`, Cloud Run revisions, App Runner deployments) and confirm `/health`.
- Memory file is backward-compatible within a version; snapshot the volume before each deploy.
- Emergency stop: scale to zero or stop the machine, and revoke the service key in the Anthropic console (stops spend within seconds).
- Teardown: delete the app, volume and secret; delete the workspace key; confirm the billing page shows no resources.

## 12. Local container check (done in cycle 29)

Docker 29.9.3 is installed on the developer Mac. Built `docker build -t poker-assistant:psa-cycle29 .`
(succeeded, image 328 MB). Ran it detached with `PSA_LLM=mock` on host port 18787: `/health` returned 200 with
`status ok`, `tables ok`, `llm mock`, `mcp down` (expected with file backend); `POST /chat` returned a valid mock reply; the
container process ran as uid 10001 (`psa`); the Docker health state was `healthy` after the start period and again 35 s later;
no `ANTHROPIC_*` variable existed in the container. The container and image were then removed; the Docker container
and image counts match the counts before the check, and nothing listens on port 18787. Nothing was pushed to any registry.
The live path in the container was not run (no key was used in this cycle).

## 13. Open items for iteration 2

- Human: choose the target and whether the service is private or public (drives `live_play_policy`, auth and retention).
- Developer: no app-level token check (A20 chose IAP; `DESIGN_HOSTED.md` section 3).
- Developer: managed memory backend only if per-user persistence is wanted on Cloud Run or multi-instance; if A18 is approved, instead build `memory_backend: none` and the stdout trace sink (PROPOSAL_MEMORY_AND_CLOUD.md section 5).
- Re-verify all prices and the Anthropic workspace-limit feature in the console on decision day.
