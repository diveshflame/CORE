# Deploying C.O.R.E. to Google Cloud Run

This runbook deploys C.O.R.E. as a **single Cloud Run service (`core-app`)** serving the FastAPI API (`/api/*`), the `/api/voice` WebSocket, `/health`, and the built React SPA (`frontend/dist`) from one origin, backed by **Cloud SQL for PostgreSQL (`core-pg`)** over Cloud Run's built-in Unix socket and **Secret Manager** for credentials.

> **Defaults & Safety**
> - Service is deployed **private** (`--no-allow-unauthenticated`) by default and accessed via `gcloud run services proxy` (public link status: private, no public unauthenticated URL).
> - Default models: ADK agent `gemini-3.5-flash-lite` (`GEMINI_MODEL`) and Live voice `gemini-3.8-live` (`GEMINI_LIVE_MODEL`). Voice cannot approve work orders (`ENABLE_VOICE_COMMIT=false`), the voice overlay supports client-side auto end-of-turn, and spoken replies are shortened by rule (`backend/app/services/voice_readback.py`).
> - `--min-instances=1 --max-instances=1` keeps in-memory ADK and voice sessions pinned to a single warm instance.
> - `--timeout=3600` (60 min max) and **HTTP/1.1 only** (no `--use-http2`) support long-lived `/api/voice` WebSockets.
> - Commands that create ongoing or usage-based charges are marked **`[BILLABLE]`**.
> - Long-running provisioning commands are marked **`[SLOW]`**.

---

## 0. Set PowerShell Variables & Authenticate

Run in Windows PowerShell from the repository root:

```powershell
$PROJECT_ID     = "<your-gcp-project-id>"
$REGION         = "asia-south1"
$SERVICE_NAME   = "core-app"
$SQL_INSTANCE   = "core-pg"
$DB_NAME        = "core"
$DB_USER        = "postgres"
$AR_REPO        = "core-repo"
$IMAGE_URI      = "$REGION-docker.pkg.dev/$PROJECT_ID/$AR_REPO/${SERVICE_NAME}:latest"
$INSTANCE_CONN  = "${PROJECT_ID}:${REGION}:${SQL_INSTANCE}"

gcloud auth login
gcloud config set project $PROJECT_ID
gcloud config set run/region $REGION
```

---

## 1. Enable Required Google Cloud APIs

```powershell
gcloud services enable `
  run.googleapis.com `
  sqladmin.googleapis.com `
  secretmanager.googleapis.com `
  artifactregistry.googleapis.com `
  cloudbuild.googleapis.com
```

---

## 2. Create Artifact Registry Repository `[BILLABLE]`

> **`[BILLABLE]`** — Artifact Registry charges for stored container image bytes (free tier covers 0.5 GB/month).

```powershell
gcloud artifacts repositories create $AR_REPO `
  --repository-format=docker `
  --location=$REGION `
  --description="C.O.R.E. Cloud Run container images"
```

---

## 3. Create Cloud SQL for PostgreSQL Instance & Database `[BILLABLE]` `[SLOW: ~5–10 min]`

> **`[BILLABLE]`** — Cloud SQL charges continuously while the instance exists (`db-f1-micro` is the smallest/cheapest tier).
> **`[SLOW: ~5–10 min]`** — Initial Cloud SQL instance provisioning typically takes 5 to 10 minutes.

1. Prompt for a strong database password (never hardcode or commit it):

```powershell
$DB_PASSWORD = Read-Host "Enter a strong password for Cloud SQL postgres user"
```

2. Create the Cloud SQL PostgreSQL 16 instance **`[BILLABLE]` `[SLOW: ~5–10 min]`**:

```powershell
gcloud sql instances create $SQL_INSTANCE `
  --database-version=POSTGRES_16 `
  --edition=ENTERPRISE `
  --tier=db-f1-micro `
  --region=$REGION `
  --root-password=$DB_PASSWORD
```

3. Create the `core` database inside `core-pg`:

```powershell
gcloud sql databases create $DB_NAME --instance=$SQL_INSTANCE
```

---

## 4. Create Secrets in Secret Manager & Grant IAM `[BILLABLE]`

> **`[BILLABLE]`** — Secret Manager charges a small monthly fee per active secret version plus per-access operations (free tier covers 6 active secret versions).

We write each secret via a temporary UTF-8 file (no BOM, no trailing `\r\n`) and immediately delete the temp file so Windows PowerShell never injects stray line endings into API keys or database URLs.

1. Enter your Gemini API key (never paste into committed files):

```powershell
$GEMINI_API_KEY = Read-Host "Enter your GEMINI_API_KEY"
```

2. Build the Cloud SQL Unix socket SQLAlchemy URL (URL-encode special characters in `$DB_PASSWORD` if any):

```powershell
$ENCODED_PW   = [System.Uri]::EscapeDataString($DB_PASSWORD)
$DATABASE_URL = "postgresql+psycopg://${DB_USER}:${ENCODED_PW}@/${DB_NAME}?host=/cloudsql/${INSTANCE_CONN}"
```

3. Enter the prototype auth secrets (never paste into committed files):

```powershell
# Generate a strong random 32-byte hex signing key for AUTH_SECRET, or enter your own
$AUTH_SECRET              = Read-Host "Enter AUTH_SECRET (e.g. 64-char random hex string)"
$DEMO_SUPERVISOR_PASSWORD = Read-Host "Enter DEMO_SUPERVISOR_PASSWORD"
$DEMO_TECHNICIAN_PASSWORD = Read-Host "Enter DEMO_TECHNICIAN_PASSWORD"
```

4. Create `core-gemini-api-key`, `core-database-url`, `core-auth-secret`, `core-demo-supervisor-password`, and `core-demo-technician-password` secrets **`[BILLABLE]`** (skip `core-gemini-api-key` and `core-database-url` if already created in an earlier deployment):

```powershell
$secretMap = @{
  "core-gemini-api-key"            = $GEMINI_API_KEY
  "core-database-url"              = $DATABASE_URL
  "core-auth-secret"               = $AUTH_SECRET
  "core-demo-supervisor-password"  = $DEMO_SUPERVISOR_PASSWORD
  "core-demo-technician-password"  = $DEMO_TECHNICIAN_PASSWORD
}

foreach ($entry in $secretMap.GetEnumerator()) {
  $tmpFile = [System.IO.Path]::GetTempFileName()
  try {
    [System.IO.File]::WriteAllText($tmpFile, $entry.Value, (New-Object System.Text.UTF8Encoding($false)))
    gcloud secrets create $entry.Key --replication-policy=automatic --data-file=$tmpFile
  } finally {
    Remove-Item -Force -ErrorAction SilentlyContinue $tmpFile
  }
}
```

5. Grant the Cloud Run runtime service account access to all secrets and Cloud SQL:

```powershell
$PROJECT_NUMBER = (gcloud projects describe $PROJECT_ID --format="value(projectNumber)").Trim()
$RUN_SA         = "${PROJECT_NUMBER}-compute@developer.gserviceaccount.com"

foreach ($secretName in @(
  "core-gemini-api-key",
  "core-database-url",
  "core-auth-secret",
  "core-demo-supervisor-password",
  "core-demo-technician-password"
)) {
  gcloud secrets add-iam-policy-binding $secretName `
    --member="serviceAccount:$RUN_SA" `
    --role="roles/secretmanager.secretAccessor"
}

gcloud projects add-iam-policy-binding $PROJECT_ID `
  --member="serviceAccount:$RUN_SA" `
  --role="roles/cloudsql.client"
```

---

## 5. Build & Push the Container Image `[BILLABLE]` `[SLOW: ~2–4 min]`

> **`[BILLABLE]`** — Cloud Build charges per build-minute beyond the daily free tier (120 build-min/day).
> **`[SLOW: ~2–4 min]`** — First build installs Node and Python dependencies cleanly inside the multi-stage `Dockerfile`.

```powershell
gcloud builds submit --tag $IMAGE_URI .
```

---

## 6. Deploy the Cloud Run Service (Private by Default) `[BILLABLE]`

> **`[BILLABLE]`** — `--min-instances=1` keeps 1 warm instance running continuously for in-memory ADK and voice sessions; remember to tear down after testing (Section 11).
> **Note:** HTTP/1.1 is left as default (do **not** pass `--use-http2`) so `/api/voice` WebSockets work cleanly.

```powershell
gcloud run deploy $SERVICE_NAME `
  --image=$IMAGE_URI `
  --region=$REGION `
  --no-allow-unauthenticated `
  --min-instances=1 `
  --max-instances=1 `
  --timeout=3600 `
  --memory=1Gi `
  --cpu=1 `
  --add-cloudsql-instances=$INSTANCE_CONN `
  --set-env-vars="GOOGLE_CLOUD_PROJECT=$PROJECT_ID,GOOGLE_CLOUD_LOCATION=$REGION,GEMINI_MODEL=gemini-3.5-flash-lite,GEMINI_LIVE_MODEL=gemini-3.8-live,GEMINI_EMBEDDING_MODEL=gemini-embedding-001,RETRIEVER_BACKEND=local,ENABLE_VOICE_COMMIT=false,AUTH_REQUIRED=true,AUTH_SESSION_TTL_SEC=28800,ENABLE_JUDGE_ONE_TAP_LOGIN=true,DEMO_SUPERVISOR_USERNAME=supervisor,DEMO_TECHNICIAN_USERNAME=technician" `
  --set-secrets="GEMINI_API_KEY=core-gemini-api-key:latest,DATABASE_URL=core-database-url:latest,AUTH_SECRET=core-auth-secret:latest,DEMO_SUPERVISOR_PASSWORD=core-demo-supervisor-password:latest,DEMO_TECHNICIAN_PASSWORD=core-demo-technician-password:latest"
```

---

## 7. Seed the Database via Cloud Run Job (`core-seed`) `[BILLABLE]`

> **`[BILLABLE]`** — Cloud Run Jobs bill only for the few seconds the seed task runs.

Create (first time) or update (subsequent deploys) and run the **idempotent** seed job (`python -m backend.db.seed`):

```powershell
# First time only:
gcloud run jobs create core-seed `
  --image=$IMAGE_URI `
  --region=$REGION `
  --set-cloudsql-instances=$INSTANCE_CONN `
  --set-env-vars="GOOGLE_CLOUD_PROJECT=$PROJECT_ID,GOOGLE_CLOUD_LOCATION=$REGION" `
  --set-secrets="DATABASE_URL=core-database-url:latest" `
  --command="python" `
  --args="-m,backend.db.seed"

# On subsequent deploys, update the existing job to use the new image:
gcloud run jobs update core-seed `
  --image=$IMAGE_URI `
  --region=$REGION `
  --set-cloudsql-instances=$INSTANCE_CONN `
  --set-env-vars="GOOGLE_CLOUD_PROJECT=$PROJECT_ID,GOOGLE_CLOUD_LOCATION=$REGION" `
  --set-secrets="DATABASE_URL=core-database-url:latest" `
  --command="python" `
  --args="-m,backend.db.seed"

gcloud run jobs execute core-seed --region=$REGION --wait
```

---

## 8. Destructive Reset-to-Seed Job (`core-reset`) — **DANGER: DESTRUCTIVE** `[BILLABLE]`

> **WARNING — DESTRUCTIVE OPERATION:** `core-reset` runs `python -m backend.db.reset --yes`, which **DROPS ALL TABLES** (deleting all work orders, sessions, audit events, and reservations) and re-seeds the factory dataset from scratch. Create/update it if you want a clean demo reset between runs, and only execute it manually when you intend to wipe the database.

1. Create (first time) or update (subsequent deploys) the job (safe — does not execute yet):

```powershell
# First time only:
gcloud run jobs create core-reset `
  --image=$IMAGE_URI `
  --region=$REGION `
  --set-cloudsql-instances=$INSTANCE_CONN `
  --set-env-vars="GOOGLE_CLOUD_PROJECT=$PROJECT_ID,GOOGLE_CLOUD_LOCATION=$REGION" `
  --set-secrets="DATABASE_URL=core-database-url:latest" `
  --command="python" `
  --args="-m,backend.db.reset,--yes"

# On subsequent deploys, update the existing job to use the new image:
gcloud run jobs update core-reset `
  --image=$IMAGE_URI `
  --region=$REGION `
  --set-cloudsql-instances=$INSTANCE_CONN `
  --set-env-vars="GOOGLE_CLOUD_PROJECT=$PROJECT_ID,GOOGLE_CLOUD_LOCATION=$REGION" `
  --set-secrets="DATABASE_URL=core-database-url:latest" `
  --command="python" `
  --args="-m,backend.db.reset,--yes"
```

2. Execute **ONLY when you want to wipe and re-seed the database**:

```powershell
# DESTRUCTIVE: drops all tables and re-seeds fresh demo data
gcloud run jobs execute core-reset --region=$REGION --wait
```

---

## 9. Verify Privately via `gcloud run services proxy`

1. In **Terminal 1**, start the authenticated local proxy to the private Cloud Run service:

```powershell
gcloud run services proxy $SERVICE_NAME --region=$REGION --port=8080
```

2. In **Terminal 2**, verify `/health`, `/api/health`, `/api/machines/K-402`, and the built SPA at `/`:

```powershell
Invoke-RestMethod http://localhost:8080/health
Invoke-RestMethod http://localhost:8080/api/health
Invoke-RestMethod http://localhost:8080/api/machines/K-402
(Invoke-WebRequest http://localhost:8080/).StatusCode
```

3. Open `http://localhost:8080` in your browser to test the full K-402 scenario, dashboard, and `/api/voice` WebSocket over the authenticated proxy.

---

## 10. Optional: Public Demo URL (`--allow-unauthenticated`)

> **SECURITY WARNING (D15):** Prototype sign-in is a **demo convenience, not security**. Even with `AUTH_REQUIRED=true`, **only `POST /api/work-orders/{id}/approve`** requires the session cookie (`401` without it, `403` for the `technician` role). Chat (`POST /api/incidents/chat`), the voice WebSocket (`/api/voice/{session_id}`), step ticks, `request-changes`, and read endpoints do **not** require sign-in, and the one-tap judge login (`Enter the demo` / `POST /api/auth/judge-login`) gives the `Shift Supervisor` role (full approval rights) to anyone who clicks it. Enabling `--allow-unauthenticated` makes the service reachable by anyone on the internet with the URL, meaning **anyone with the public link can use the demo's Gemini quota, enter the demo, and approve work orders / reserve inventory**. Keep the service private (`--no-allow-unauthenticated`, accessed via `gcloud run services proxy`) unless temporary public demo access is explicitly accepted, and revoke or tear down immediately afterward.

To enable public access (optional):

```powershell
gcloud run services add-iam-policy-binding $SERVICE_NAME `
  --region=$REGION `
  --member="allUsers" `
  --role="roles/run.invoker"

gcloud run services describe $SERVICE_NAME --region=$REGION --format="value(status.url)"
```

To revoke public access again:

```powershell
gcloud run services remove-iam-policy-binding $SERVICE_NAME `
  --region=$REGION `
  --member="allUsers" `
  --role="roles/run.invoker"
```

---

## 11. Teardown / Cleanup (Stop All Billing)

Run these commands after testing to delete the Cloud Run service, Cloud Run Jobs, Cloud SQL instance, Secret Manager secrets, and Artifact Registry images:

```powershell
# 1. Delete Cloud Run service (stops min-instances=1 billing immediately)
gcloud run services delete $SERVICE_NAME --region=$REGION --quiet

# 2. Delete Cloud Run Jobs
gcloud run jobs delete core-seed  --region=$REGION --quiet
gcloud run jobs delete core-reset --region=$REGION --quiet

# 3. Delete Cloud SQL PostgreSQL instance [SLOW: ~2-5 min] (stops DB billing)
gcloud sql instances delete $SQL_INSTANCE --quiet

# 4. Delete Secret Manager secrets
gcloud secrets delete core-gemini-api-key           --quiet
gcloud secrets delete core-database-url             --quiet
gcloud secrets delete core-auth-secret              --quiet
gcloud secrets delete core-demo-supervisor-password --quiet
gcloud secrets delete core-demo-technician-password --quiet

# 5. Delete Artifact Registry repository & stored container images
gcloud artifacts repositories delete $AR_REPO --location=$REGION --quiet
```
