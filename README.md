# ShilpVani

**ShilpVani** is a real-time, hands-free, voice-first AI workshop co-pilot powered by the **Gemini Live API**. It processes noisy, code-switched (*Hinglish*) speech over low-latency bidirectional audio (`16 kHz` uplink / `24 kHz` downlink) to check marble slab inventory, calculate deterministic INR quotes with mid-sentence barge-in (`<150 ms` cutoff), gate out-of-policy discounts (`> 5%`) behind Shop Owner approval, update sequential *karigar* carving stages, and dispatch itemized WhatsApp receipts.

---

## Architecture & Documentation

* [Product Requirements (`docs/PRD.md`)](docs/PRD.md)
* [Design System (`docs/Design.md`)](docs/Design.md)
* [System Architecture (`ARCHITECTURE.md`)](ARCHITECTURE.md)
* [Database Specification (`docs/DATABASE.md`)](docs/DATABASE.md)
* [API & Integration Specification (`docs/API.md`)](docs/API.md)
* [Agent Engineering Rules (`docs/AGENTS.md`)](docs/AGENTS.md)

---

## Local Development & Verification

### Prerequisites
* **Python 3.11+** (tested with `.venv`)
* **Node.js 20+** and **npm 10+**

### 1. Environment Configuration
Copy `.env.example` to `.env` (never commit `.env` or real secrets):

```bash
cp .env.example .env
```

Generate a salted PBKDF2 hash for `OWNER_PIN_HASH` (replacing `YOUR_4_DIGIT_PIN` with your chosen 4-digit Owner PIN):

```bash
.venv/bin/python -c "from backend.app.domain.policy import hash_owner_pin; print(hash_owner_pin('YOUR_4_DIGIT_PIN'))"
```

### 2. Run & Verify Locally
```bash
# Development mode (FastAPI reload on :8080 + Vite dev server on :5173)
npm run dev

# Static checks, full backend + frontend tests, and production build
npm run typecheck
npm run lint
npm run test
npm run build

# Unified production-style local server (serves compiled frontend/dist + API on :8080)
npm run start
```

---

## Google Cloud Run Production Deployment

### 1. Enable Required Google Cloud APIs & Authenticate
Install the [Google Cloud CLI](https://cloud.google.com/sdk/docs/install), configure local Application Default Credentials (`gcloud auth application-default login`), and enable required APIs:

```bash
gcloud auth login
gcloud auth application-default login
gcloud config set project shilpvani

gcloud services enable \
  aiplatform.googleapis.com \
  run.googleapis.com \
  secretmanager.googleapis.com \
  cloudbuild.googleapis.com \
  artifactregistry.googleapis.com \
  firestore.googleapis.com
```

### 2. Configure IAM & Secrets in Google Cloud Secret Manager
Never hardcode credentials or deploy `.env` files. Vertex AI Gemini Live authenticates via Application Default Credentials / Cloud Run runtime IAM (`roles/aiplatform.user`), and application secrets are stored in Secret Manager (`roles/secretmanager.secretAccessor`):

```bash
# Grant Cloud Run runtime service account access to call Vertex AI Gemini Live
gcloud projects add-iam-policy-binding shilpvani \
  --member="serviceAccount:YOUR_PROJECT_NUMBER-compute@developer.gserviceaccount.com" \
  --role="roles/aiplatform.user"

# 1. Session HMAC Signing Secret (32+ random bytes)
gcloud secrets create SESSION_SECRET --replication-policy="automatic"
openssl rand -hex 32 | tr -d '\n' | gcloud secrets versions add SESSION_SECRET --data-file=-

# 2. Salted PBKDF2 Owner PIN Hash
gcloud secrets create OWNER_PIN_HASH --replication-policy="automatic"
echo -n "YOUR_PBKDF2_OWNER_PIN_HASH" | gcloud secrets versions add OWNER_PIN_HASH --data-file=-

# 3. (Optional) Twilio WhatsApp Credentials — omit to run in SANDBOX dry-run mode
gcloud secrets create TWILIO_ACCOUNT_SID --replication-policy="automatic"
echo -n "YOUR_TWILIO_ACCOUNT_SID" | gcloud secrets versions add TWILIO_ACCOUNT_SID --data-file=-

gcloud secrets create TWILIO_AUTH_TOKEN --replication-policy="automatic"
echo -n "YOUR_TWILIO_AUTH_TOKEN" | gcloud secrets versions add TWILIO_AUTH_TOKEN --data-file=-

# Grant Cloud Run runtime service account access to secrets
for SECRET in SESSION_SECRET OWNER_PIN_HASH TWILIO_ACCOUNT_SID TWILIO_AUTH_TOKEN; do
  gcloud secrets add-iam-policy-binding "$SECRET" \
    --member="serviceAccount:YOUR_PROJECT_NUMBER-compute@developer.gserviceaccount.com" \
    --role="roles/secretmanager.secretAccessor"
done
```

### 3. Database Persistence & Security Rules

#### MVP (v1.0): SQLite WAL Mode
* On startup, `SQLiteRepository` applies `PRAGMA journal_mode=WAL`, `foreign_keys=ON`, `PRAGMA user_version` forward migrations (`CREATE TABLE IF NOT EXISTS`), and idempotent workshop seeding (only when `marble_inventory` is empty—existing data is never overwritten).
* **Important Cloud Run Persistence Rule:** Cloud Run local filesystems are ephemeral across container replacements. For pilot/production SQLite persistence, mount a Cloud Run persistent volume (e.g., GCS/Filestore volume mount at `/data`) and set `DATABASE_URL=sqlite+aiosqlite:////data/shilpvani.db`, keeping `--max-instances=1` to prevent split-brain writes.

#### Scale-Out (v2.0+): Cloud Firestore Security Rules
When scaling horizontally (`--max-instances > 1`) with Cloud Firestore and Firebase Auth, deploy strict owner-bound `firestore.rules` (zero insecure defaults):

```javascript
rules_version = '2';
service cloud.firestore {
  match /databases/{database}/documents {
    match /users/{userId}/interactions/{interactionId} {
      allow read, write: if request.auth != null && request.auth.uid == userId;
    }
  }
}
```

### 4. Build & Deploy to Google Cloud Run
Deploy the multi-stage `Dockerfile` (`node:20-alpine` frontend build + `python:3.11-slim` non-root ASGI runtime) with session affinity and extended WebSocket timeouts:

```bash
gcloud run deploy shilpvani \
  --source . \
  --region asia-south1 \
  --platform managed \
  --allow-unauthenticated \
  --session-affinity \
  --timeout=3600 \
  --max-instances=1 \
  --min-instances=1 \
  --set-env-vars="APP_ENV=production,GOOGLE_CLOUD_PROJECT=shilpvani,GOOGLE_CLOUD_LOCATION=global,DATABASE_URL=sqlite+aiosqlite:////app/data/shilpvani.db,MAX_AUTO_DISCOUNT_PCT=5.0,APPROVAL_TIMEOUT_SECONDS=30,SESSION_TTL_SECONDS=28800,TWILIO_WEBHOOK_AUTH_ENABLED=false" \
  --set-secrets="SESSION_SECRET=SESSION_SECRET:latest,OWNER_PIN_HASH=OWNER_PIN_HASH:latest" \
  --port=8080
```

*(If mounting a persistent volume at `/data`, set `DATABASE_URL=sqlite+aiosqlite:////data/shilpvani.db`. If enabling live Twilio WhatsApp and signed delivery webhooks, also bind `TWILIO_ACCOUNT_SID` and `TWILIO_AUTH_TOKEN`, set `TWILIO_WEBHOOK_AUTH_ENABLED=true`, and set `TWILIO_STATUS_CALLBACK_BASE_URL=https://<YOUR_CLOUD_RUN_URL>`.)*

### 5. Apply Campaign Verification Label
Register the deployed Cloud Run service for challenge verification:

```bash
gcloud run services update shilpvani \
  --update-labels=dev-tutorial=cloud-run-ai-challenge \
  --region=asia-south1
```

### 6. Post-Deployment Verification
Verify health and HTTPS readiness against the deployed Cloud Run URL:

```bash
curl -sSf "https://<YOUR_CLOUD_RUN_URL>/api/v1/health"
```

Expected response: `{"status":"ok","db":"connected","whatsapp_mode":"SANDBOX","max_auto_discount_pct":5.0,"app_env":"production","metadata":{}}`.
