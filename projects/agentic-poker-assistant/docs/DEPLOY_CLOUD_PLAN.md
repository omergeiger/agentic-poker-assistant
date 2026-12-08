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
> the cycle 29 baseline. Superseded since H0 (cycle 34 onward): the image now sets `PSA_MEMORY_BACKEND=none` and `PSA_TRACE_SINK=stdout`
> (see the `Dockerfile`), so the cycle 29 statements below that the image sets `file` and writes traces to files only are out of date.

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

## 14. Hosted rollout runbook (Google Cloud Run + IAP; human-run, paper only)

Status: written in cycle 42 from `DESIGN_HOSTED.md` revision 3 (approved, A21), which is authoritative; where this section and sections 3 to 13 above differ,
this section and `DESIGN_HOSTED.md` win. Nothing here has been executed (D5: no account, no project, no resource, no spend). Every command is a plan for the
human; flag spellings are marked "verify" where `DESIGN_HOSTED.md` says they were not checked against `--help`, and the human runs `gcloud ... --help` first.
Placeholders in capitals (`PROJECT_ID`, `PROJECT_NUMBER`, `REGION`, `SERVICE`, `REPO`, `IMAGE_DIGEST`, `USER_EMAIL`) are filled in by the human. The Anthropic key is never
typed into a shell, a chat, a file or a command line in this runbook (D4, D9).

### 14.1 Prerequisites

1. The build is green on the Mac: `H0` to `H7` merged, full mocked suite passing (1402 passed, 1 skipped in `TEST_PLAN.md` 19a-FINAL), secret scan clean.
2. Optional but recommended: run the local container check once (`PSA_CONTAINER_CHECK=1 .venv/bin/python -m pytest -q tests/test_hosted_h5.py`, needs Docker). It runs with `PSA_LLM=mock`, uses no key and removes the container and image.
3. A Google Account that will own a new Google Cloud project, with billing enabled on it (a billing account is required to deploy; this is the human's decision and the first spend-capable step).
4. `gcloud` installed and logged in as that account (`gcloud auth login`; short-lived user credentials, no service-account key files, no key in the repo).
5. Admin roles on the project (`DESIGN_HOSTED.md` 3.2, source S1): Cloud Run Admin, IAP Policy Admin, Service Account User on the service identity, IAP Settings Admin, OAuth Config Editor. The project owner role covers them.
6. A second real Google Account (a Gmail address) for AT-3, and a note of the existing Anthropic workspace spend limit (14.7).
7. The Anthropic key already exists (shared workspace, `DESIGN_HOSTED.md` 8.2). It is copied once, in the browser, into Secret Manager (14.3); it never passes through the CLI history or this repository.
8. The decision that the cost rule holds: zero fixed monthly infrastructure cost (14.9). Any step that would add a fixed-charge component stops and goes to the human.

### 14.2 One-time project setup (console first, then gcloud)

Use the Google Cloud console for the first IAP enablement (S1 recommends it, and an OAuth client cannot be created programmatically in a project without an organization).

1. Create a project (no organization: a personal project). Record `PROJECT_ID` and `PROJECT_NUMBER`. Pick one `REGION` and use it everywhere.
2. Link billing, then immediately set the budget and alert (14.7) before creating anything else.
3. Enable APIs (console "APIs and services", or `gcloud services enable run.googleapis.com artifactregistry.googleapis.com secretmanager.googleapis.com logging.googleapis.com iap.googleapis.com`). Verify the list against the console on the day.
4. Create an Artifact Registry Docker repository `REPO` in `REGION` (human action; the image push is the human's, never an agent's).
5. Build and push the image from the Mac (same Dockerfile as the local check; `docker build --platform linux/amd64 -t REGION-docker.pkg.dev/PROJECT_ID/REPO/poker-assistant:v1 .`, then `docker push`; the Cloud Run platform architecture must be checked on the day). Record the digest `IMAGE_DIGEST` and deploy by digest. The image contains no key and no `.env`.
6. IAP with a custom OAuth client, no organization (`DESIGN_HOSTED.md` 3.2, ADR-24; a Google-managed client works only for internal users inside an organization, S5):
   1. Do this after the first deploy in 14.4 (the service must exist). Console: Cloud Run, the service, Security, "Require authentication", select "Identity-Aware Proxy (IAP)".
   2. Choose "Configure consent screen". Audience type External (accepted, D-11). Fill app name and a support email; no sensitive scopes are needed. An Internal brand does not work for outside users (S1).
   3. Choose "Auto generate credentials" so that IAP sets up the custom OAuth client at the project level (S1). Manual alternative: a Web application OAuth client with redirect URI `https://iap.googleapis.com/v1/oauth/clientIds/CLIENT_ID:handleRedirect`, applied with `gcloud iap settings set`.
   4. If the console reports "Setting IAM permissions failed" on first enablement, enable IAP again or set the IAM policy by hand (S1).
   5. The OAuth client secret stays with the admin and IAP settings. It is not an app secret and never enters the image or the repo.
   6. Consent screen publishing status: if it is "Testing" and blocks outside Gmail users, add them as test users or publish the app; record what happened (AT-3). Expect possible unverified-app warnings; unverified, `DESIGN_HOSTED.md` risk 3.
   7. Check that no purchase or upgrade step appears in the console. If one does, stop (risk 4, "customizing IAP" is a paid Chrome Enterprise Premium feature per S3).

### 14.3 Secret Manager for the Anthropic key

1. Console, Security, Secret Manager, "Create secret": name `anthropic-api-key`, paste the key into the console value box (browser only), default replication, no rotation schedule (rotation notifications beyond 3 are charged, S13), no expiry needed.
2. Keep 6 or fewer active versions (destroy old ones) so the secret stays free (S13).
3. Create a dedicated runtime service account `psa-runtime` (no roles other than the next line) and grant it `roles/secretmanager.secretAccessor` on this one secret only (not project-wide).
4. The key is delivered as an environment variable at instance start, pinned to a version number (S12), never `latest`. Rotation: add a version, deploy a new revision pinned to it, run `/health` and one question, then revoke the old key in the Anthropic console. Revoking stops the live eval as well (shared workspace, `DESIGN_HOSTED.md` 8.2).
5. Never run `gcloud secrets versions access`, `echo`, `env` or any logging command against the secret value during the rollout.

### 14.4 The deploy command

Run once the repository, the image digest, the secret and the service account exist. `PSA_IAP_AUDIENCE` is the exact string `/projects/PROJECT_NUMBER/locations/REGION/services/SERVICE` (`PROJECT_NUMBER` is the numeric id, not `PROJECT_ID`); startup fails by design if `PSA_HOSTED=1` and the audience is unset or malformed.

```
gcloud run deploy SERVICE \
  --project=PROJECT_ID --region=REGION \
  --image=REGION-docker.pkg.dev/PROJECT_ID/REPO/poker-assistant@IMAGE_DIGEST \
  --service-account=psa-runtime@PROJECT_ID.iam.gserviceaccount.com \
  --no-allow-unauthenticated --iap \
  --max-instances=1 --min-instances=0 \
  --concurrency=4 --cpu=1 --memory=512Mi --timeout=120 \
  --port=8787 \
  --set-env-vars=PSA_HOSTED=1,PSA_IAP_AUDIENCE=/projects/PROJECT_NUMBER/locations/REGION/services/SERVICE,PSA_LLM=live,PSA_MEMORY_BACKEND=none,PSA_TRACE_SINK=stdout,PSA_HOST=0.0.0.0,PSA_PORT=8787 \
  --set-secrets=ANTHROPIC_API_KEY=anthropic-api-key:VERSION_NUMBER
```

Notes on each choice (all flags: verify against `gcloud run deploy --help` on the day, `DESIGN_HOSTED.md` 17 step 5):

- `--no-allow-unauthenticated --iap`: never `--allow-unauthenticated`, never `allUsers` or `allAuthenticatedUsers` on the service (AT-1 checks it). The default `run.app` URL stays enabled and is covered by IAP (S1); keep ingress at `all` (internal-only ingress would block browsers).
- `--max-instances=1`: required for correctness (in-RAM sessions, limiter and budget counters) and for cost. `--min-instances=0`: never 1 or more (fixed idle charge, 14.9).
- `--concurrency=4`: must be above 1 so that a second question reaches the app and gets the immediate 429 `busy` instead of queueing at the platform. The app holds the one-at-a-time lock itself.
- `--timeout=120`: above the 60 s `question_timeout_s`. `PSA_PORT` and `--port` both 8787 (the image default), so no `PORT` mapping is needed.
- `PSA_HOSTED=1` is deliberately not baked into the image (a stray run of the image stays in local mode); the deploy command must carry it, with `PSA_IAP_AUDIENCE` and `PSA_LLM=live`. `PSA_LIVE_PLAY_POLICY` is left unset, so the default `warn` applies; the switch is 14.6.
- `PSA_MEMORY_BACKEND=none` and `PSA_TRACE_SINK=stdout` repeat the image defaults on purpose so the revision shows them in the console. No volume, no `/data`.
- The first successful deploy has no IAP policy yet. Right after it, complete 14.2 step 6, then grant exactly one invoker: `gcloud run services add-iam-policy-binding SERVICE --region=REGION --member=serviceAccount:service-PROJECT_NUMBER@gcp-sa-iap.iam.gserviceaccount.com --role=roles/run.invoker` (the console grants it automatically; with gcloud it is explicit; S1).
- Record: the revision name, the image digest, the secret version number and a snapshot of `gcloud run services get-iam-policy SERVICE --region=REGION` for the AT-1 comparison.
- Do not pass the key with `--set-env-vars`. Do not add `--allow-unauthenticated` to "test quickly".

### 14.5 IAP access list: add and remove users (no redeploy)

The access list is the enable-list (ADR-25). The app holds no user list.

- Add, console: Cloud Run, the service, Security, IAP, "Edit policy", add the principal with role "IAP-secured Web App User" (`roles/iap.httpsResourceAccessor`).
- Add, gcloud (S1): `gcloud iap web add-iam-policy-binding --member=user:USER_EMAIL --role=roles/iap.httpsResourceAccessor --region=REGION --resource-type=cloud-run --service=SERVICE`
- Remove: the matching `gcloud iap web remove-iam-policy-binding` with the same arguments (spelling: verify with `--help`), or remove the principal in the console.
- Principals can be Google Accounts, Google Groups, service accounts or Workspace domains (S6). A Google Group managed by the admin is a convenient single entry for the small group; do not add a whole domain or `allAuthenticatedUsers`.
- List who has access: `gcloud iap web get-iam-policy --region=REGION --resource-type=cloud-run --service=SERVICE` (verify). Review the list monthly.
- Removal delay is not documented; AT-3 measures it. Until it is measured, treat removal as effective within minutes at best, and use the emergency stop in 14.8 if urgent.
- A removed user's open sessions become unreachable and expire after the 3600 s idle TTL. Each user needs a Google Account; scripts and curl are not supported (`DESIGN_HOSTED.md` 3.3).

### 14.6 Switching live_play_policy to refuse (environment variable, new revision)

The default is `warn` (D1 as amended, ADR-21). To switch to the canned refusal with no model call, which is also cheaper, set the non-secret variable and create a new revision from the same image (no rebuild):

```
gcloud run services update SERVICE --region=REGION --update-env-vars=PSA_LIVE_PLAY_POLICY=refuse
```

(flag spelling: verify.) Consequences, to tell the group beforehand: the instance restarts, in-RAM sessions end (the page shows the 404 and offers a new session) and the limiter and daily-budget counters reset (`DESIGN_HOSTED.md` 6 and 9). The value is read once when the agent is built, so a variable change without a new revision has no effect. Check: after the revision is serving, ask a live-play style question and confirm the refusal reply and that `/chat` shows no model cost for it. Switch back with `--update-env-vars=PSA_LIVE_PLAY_POLICY=warn` (a new revision again) or `--remove-env-vars=PSA_LIVE_PLAY_POLICY`. The eval harness always forces `refuse`, so the deployed value never alters eval results.

### 14.7 Spend limits and budget alert (set before the first real question)

Two different mechanisms; only the first is a hard ceiling.

1. **Anthropic Console workspace spend limit (hard).** The existing limit is shared with the live eval (`DESIGN_HOSTED.md` 8.2). Open the Console, confirm the monthly spend limit is set and that its amount is below the monthly tolerance the human accepts for hosted use plus eval use together (the amount is the human's decision; this plan adds no new figure). Re-check weekly in the first month. The service's own 2.00 USD per UTC day budget resets on every restart and is only a soft limit (section 6 of the design).
2. **Google Cloud billing budget and alerts (alerts only, not a cap).** Console, Billing, Budgets and alerts, "Create budget" scoped to the project: set the budget amount to the human's monthly tolerance for Google charges (the design expects 0 within free tiers, so any non-zero charge is an anomaly) and alert thresholds at 50, 80 and 100 percent, email to the admin. A budget does not stop spending (section 9 above). The cost of budget alerts was not read and is an accepted open risk (A21): AT-6 checks the billing page. Optional kill switch (a Pub/Sub action that disables billing or scales the service to zero) adds moving parts; leave it out unless the human asks.
3. Console check, once: Cloud Run service page shows max instances 1 and min instances 0. Billing reports page: filter by project, confirm no fixed-charge SKU after AT-6.

### 14.8 Log retention (30 days), rollback, emergency stop and teardown

Retention (AT-5; `DESIGN_HOSTED.md` 7.4, sources S9, S10):
1. Before the first real question: `gcloud logging buckets describe _Default --location=global --project=PROJECT_ID` and confirm `retentionDays: 30`.
2. Make it explicit and drift-proof: `gcloud logging buckets update _Default --location=global --project=PROJECT_ID --retention-days=30` (applies going forward only). No custom bucket, sink or exclusion is needed.
3. The 30 days apply to everything in `_Default` for the project. There is no per-entry deletion on request; the notice promises retention-based deletion only. Traces hold question text and the user's email and the admin can read them.
4. Do not raise retention above 30 days: S11 lists a retention charge only beyond 30 days.

Rollback (a bad revision, a failed check):
1. `gcloud run revisions list --service=SERVICE --region=REGION`, then `gcloud run services update-traffic SERVICE --region=REGION --to-revisions=PREVIOUS_REVISION=100` (verify). Confirm with one question. Sessions end and counters reset on any revision change; there is no data to restore (no memory store).
2. A wrong secret version: deploy a new revision pinned to the previous version number.
3. Keep the previous image digest in the registry until the new one has passed AT-4 and AT-6 (a second tag may cross the free Artifact Registry amount, section 14.9; delete old images afterwards).

Emergency stop, fastest first:
1. Remove all principals from the IAP access list (no redeploy, effective at IAP; propagation delay unmeasured until AT-3).
2. `gcloud run services update SERVICE --region=REGION --max-instances=0` (verify; or delete the service).
3. Revoke the Anthropic key in the Console (stops spend within seconds; also stops the live eval).

Teardown (leave nothing billable):
1. Delete the Cloud Run service; delete the images and the repository in Artifact Registry; delete the secret `anthropic-api-key` (all versions); delete the service account `psa-runtime`.
2. Delete the IAP OAuth client and the consent screen app (Google Auth Platform) if the project is not reused.
3. No log cleanup step is needed: the logs age out under the 30-day retention, or go with the project.
4. Either delete the whole project (simplest; unbilled after the shutdown period) or unlink billing. Delete the billing budget.
5. Rotate or revoke the Anthropic key if it will not be used (note the eval depends on it). Check that the billing page shows no active resources and no charge line.

### 14.9 Zero fixed monthly cost rule and the flagged components

The rule (NFR-15, ADR-33): the hosted deployment has zero fixed monthly infrastructure cost: no load balancer and no component with a fixed monthly charge. Verified prices below are copied from `DESIGN_HOSTED.md` 10, each read on its official page on 2026-12-08; nothing here is from memory. Fixed-charge components are flagged as FIXED and are out of scope; adding any of them stops and goes to the human.

| Item | Rule for this runbook | Source URL (retrieved 2026-12-08) |
|---|---|---|
| IAP enabled directly on Cloud Run | no charge for the IAP feature set used; no load balancer needed | https://cloud.google.com/iap/pricing ; https://docs.cloud.google.com/iap/docs/enabling-cloud-run |
| Cloud Run, request-based billing, min instances 0 | not billed while idle; free tier of 180,000 vCPU-seconds, 360,000 GiB-seconds and 2 million requests per month; requests denied by IAM policy are not billed | https://cloud.google.com/run/pricing |
| FIXED: `min-instances` of 1 or more | idle rate 0.0000025 per vCPU-second and per GiB-second; about 9.72 USD per month for 1 vCPU and 0.5 GiB kept warm (arithmetic in the design). Never set | https://cloud.google.com/run/pricing |
| FIXED: Cloud Run Ambient networking sidecar | 10 USD per month per sidecar while an instance runs. Not used | https://cloud.google.com/run/pricing |
| FIXED: external load balancer (IAP via load balancer) | charges apply per the IAP pricing page; not used | https://cloud.google.com/iap/pricing |
| FIXED: Serverless VPC Access connector, committed use discounts | compute charge or a commitment. Not used | https://cloud.google.com/run/pricing |
| Chrome Enterprise Premium features of IAP (customization, custom access levels, device attributes) | paid; not used; the consent-screen step must show no purchase (risk 4) | https://cloud.google.com/iap/pricing |
| Secret Manager | first 6 active versions free; first 10,000 access operations per month free | https://cloud.google.com/secret-manager/pricing |
| Cloud Logging, `_Default` 30 days | storage includes up to 30 days; first 50 GiB per project per month free; a retention charge applies only beyond 30 days | https://cloud.google.com/logging/pricing |
| Artifact Registry | first 0.5 GiB-month free, then about 0.10 USD per GiB-month; the image is about 328 MB locally (compressed stored size not measured) | https://cloud.google.com/artifact-registry/pricing |

Not read and therefore unpriced: Cloud Billing budget alerts, Cloud Monitoring and uptime checks (none planned: an IAP-protected `/health` cannot be probed from outside), networking beyond the free GiB. Do not add an uptime check. The Anthropic API is the only expected cost (about 0.01 USD per question typical, 0.08 hard cap per question, project data); it is variable, not fixed, and is bounded by the workspace limit.

### 14.10 Acceptance tests AT-1 to AT-6: ordered human-run checklist

Run in this order. Record each result (command output, time, pass or fail) in `TEST_PLAN.md` under a new "hosted rollout" heading. Do not give the URL to any user before AT-4 passes. Steps that use a live model call are one question only.

**AT-1 lock-down (before any user is added).**
1. `gcloud run services get-iam-policy SERVICE --region=REGION` lists no `allUsers` and no `allAuthenticatedUsers`, and lists exactly one invoker: `serviceAccount:service-PROJECT_NUMBER@gcp-sa-iap.iam.gserviceaccount.com` with `roles/run.invoker`.
2. `gcloud run services describe SERVICE --region=REGION` shows `Iap Enabled: true` (S1) and max instances 1, min instances 0.
- PASS: every condition in steps 1 and 2 holds (no public principal, exactly the one invoker, `Iap Enabled: true`, max 1, min 0). FAIL: any other principal or IAP not enabled: remove the grant or fix it, re-run AT-1, do not continue.

**AT-2 anonymous.**
1. From a private browser window with no Google session and from `curl -i https://SERVICE_URL/` (no credentials) request the `run.app` URL; also `/health` and `/chat` (POST with an empty JSON body).
- PASS: no application content for any of them (a Google sign-in redirect or a 401 or 403 from IAP or Cloud Run; no chat page, no JSON from the app, no `/health` body). FAIL: any application response: run the emergency stop (14.8), repair AT-1, restart at AT-1.

**AT-3 access list (second real Gmail account).**
1. Admin account is on the list. With the second Gmail account (not listed), open the URL in a private window and sign in: expect refusal (IAP access denied). If the consent screen blocks sign-in itself ("Testing" status, unverified app), record it and add the account as a test user or publish the app (14.2 step 6), then retry.
2. Add the second account (14.5). Reload: the page loads with no redeploy. Record the time from adding to first success.
3. Remove it again. Reload and retry until refused; record the delay.
- PASS: refused when not listed, works after adding without a redeploy, refused again after removal, both delays recorded (an unusually long removal delay is recorded as a finding for the human, not an automatic fail). FAIL: access without being listed, or no refusal after removal within a reasonable wait (then use the emergency stop for urgent removals and report to the human).

**AT-4 identity (GO/NO-GO).** Use the admin account, add the second account again for this test.
1. Open the URL in a normal browser window while signed in: the page loads with the notice bar fixed at the top (this is also the first real browser look at H6; confirm it renders and a reply renders).
2. Start a session and ask one real, cheap, in-scope question. Expected: a normal answer, no 401.
3. In Cloud Logging (Logs Explorer, resource Cloud Run Revision, service SERVICE) find that question's trace record. Its `user` field must equal the signed-in account email in lowercase, and no `Authorization`, cookie or key value appears in any line.
4. Confirm the JWT reached the container and verified with the deployed audience: there is no `unauthenticated` or `identity_mismatch` record for this flow, and the first real fetch of the Google IAP public keys worked (a key-fetch failure would show as a 401; the first failed fetch blocks a retry for 5 minutes, design 13.1 note e).
5. Open the service URL with a second account in a second browser profile and confirm each account sees only its own session (a session id from one cannot be used by the other: 404).
6. Confirm the deploy carried `PSA_HOSTED=1`: the chat page loading in step 1 proves it (local mode answers `GET /` with 404, and an anonymous request never reaches the container behind IAP, so there is nothing to probe from outside). Also check the revision's environment variables in the console show `PSA_HOSTED`, `PSA_IAP_AUDIENCE` and `PSA_LLM=live`.
- PASS (GO): steps 1 to 6 hold, in particular `user` equals the verified email. FAIL (NO-GO): no identity reaches the container, verification fails with the deployed `aud`, or `user` is empty or wrong. STOP RULE: if AT-4 fails, hosting stops. Run the emergency stop (14.8 step 1 and 2), tell no user, do not try an app change, a load balancer or `--allow-unauthenticated` as a workaround (cost rule, ADR-33, lock-down rule), record the evidence in `TEST_PLAN.md` and return the question to the human. Only a wrong `PSA_IAP_AUDIENCE` string is a legitimate quick fix: correct it with `--update-env-vars` (a new revision), then re-run AT-4 once; a second failure is NO-GO.

**AT-5 retention and notice.**
1. `gcloud logging buckets describe _Default --location=global --project=PROJECT_ID` shows `retentionDays: 30`.
2. The notice is visible at the top of the page and is exactly the sentence in `DESIGN_HOSTED.md` 7.1; the `POST /session` JSON (browser developer tools, Network tab) carries it in a separate `notice` field, and no reply text contains it.
- PASS: both hold. FAIL: retention is not 30 (set it per 14.8 and re-check) or the notice is missing or altered (code defect: stop, report).

**AT-6 limits and cost.**
1. Ask one real question (the AT-4 question counts if its trace carries a cost line). Compare three sources: the trace `cost` line in Cloud Logging, the question's cost in the answer or trace, and the Anthropic Console usage page for the workspace (allow for reporting delay).
2. Billing page (console, Billing, Reports, filter this project): no fixed-charge line, no SKU for load balancing, Cloud Run minimum instances, sidecar, VPC connector or IAP customization. Costs for Cloud Run, Secret Manager, Logging and Artifact Registry are 0 or within free tiers (billing reports can lag a day: re-check the next day).
3. Confirm the 14.7 budget alert exists, the Anthropic spend limit is set, and `max-instances 1`, `min-instances 0` are still shown.
- PASS: the three cost views agree within the reporting delay (about 0.01 USD typical, never above the 0.08 cap), and no fixed-charge line. FAIL: a fixed-charge line, a cost mismatch that cannot be explained, or an uncapped setting: run the emergency stop, remove the component, and report to the human before continuing.

Rollout is complete when AT-1 to AT-6 all pass and are recorded. Then, and only then: give the URL to the listed users, tell them the notice, and review the Anthropic usage page weekly in the first month.
