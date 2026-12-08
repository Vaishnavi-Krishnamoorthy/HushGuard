# HushGuard – Full System Integration Guide

## 1. System Architecture

HushGuard connects four components across dedicated feature branches targeting `main`:

```text
┌───────────────────────────┐        HTTPS / REST + WSS (ticket subprotocol)       ┌──────────────────────────────────┐
│  React + Vite Frontend    │ ◄──────────────────────────────────────────────────► │  FastAPI Backend (:8000)         │
│  (frontend/, :5173)       │    JWT Access (memory) + Rotating Refresh Token      │  - Auth / Argon2id / JWT           │
└───────────────────────────┘                                                      │  - Emergencies & Idempotency       │
                                                                                   │  - Live GPS & Sharing Sessions     │
┌───────────────────────────┐        POST /api/v1/emergencies                      │  - AES-256-GCM Audio Evidence      │
│  AI Acoustic Engine       │ ───────────────────────────────────────────────────► │  - Twilio / FCM / SMTP Adapters    │
│  (ai-engine/, :8001)      │   Authorization: Bearer <AI_ENGINE_TOKEN>            │  - WebSocket Manager               │
│  - Spectral Denoise + VAD │   Idempotency-Key: ai-<source_event_id>              └────────────────┬─────────────────┘
│  - Log-Mel + MFCC CNN     │                                                                       │ SQLAlchemy 2.0 + Alembic
│  - ONNX Runtime Inference │                                                                       ▼
│  - DETECT→VERIFY→ASSESS→  │                                                      ┌──────────────────────────────────┐
│    ALERT Risk Engine      │                                                      │  PostgreSQL 16+ (or SQLite dev)  │
└───────────────────────────┘                                                      └──────────────────────────────────┘

┌───────────────────────────┐
│  Android Companion App    │   Status: NOT YET IMPLEMENTED (branch `feature/android-background` contains only README.md)
│  (android-app/)           │   Background microphone streaming on mobile awaits Android implementation.
└───────────────────────────┘
```

## 2. Component Communication & Contracts

### Frontend ↔ Backend (`backend/docs/api-contract.md` v1.0)
- **Base Path:** `/api/v1` (`VITE_API_BASE_URL=http://localhost:8000`).
- **CORS:** Backend `CORS_ORIGINS` must include Vite's origin (`http://localhost:5173,http://127.0.0.1:5173`) in addition to `http://localhost:3000`.
- **Auth & Session Handling:**
  - `POST /api/v1/auth/register` & `POST /api/v1/auth/login` return a 15-minute `access_token` (kept in JS memory) and an opaque single-use `refresh_token` (`sessionStorage`).
  - `frontend/src/services/apiClient.ts` performs single-flight rotation via `POST /api/v1/auth/refresh` upon `401`. Reusing an already-rotated refresh token revokes the entire token family (`401 TOKEN_REVOKED`).
- **WebSockets:** Frontend requests a 60-second single-use ticket via `POST /api/v1/auth/ws-ticket` and connects to `/api/v1/ws/emergencies/{event_id}`, `/api/v1/ws/location/{session_id}`, or `/api/v1/ws/notifications` using subprotocols `["hushguard.v1", "ticket.<secret>"]`.

### AI Engine ↔ Backend
- **Local Inference:** `ai-engine` runs ONNX Runtime on `ai-engine/models/hushguard_cnn.onnx` over 2.0-second windows (0.5s hop) at 16 kHz mono.
- **False-Positive Prevention (`DETECT → VERIFY → ASSESS → ALERT`):**
  - Single isolated `shouting`, `laughing`, `door_slamming`, `sharp_impacts`, or `crying` windows never set `should_alert=true`.
  - Alerts require confidence verification (`>= 0.52`), noise-floor gating, and multi-window temporal persistence or high-risk event combinations (e.g., `glass_breaking` + `screaming`).
- **Ingestion Contract (`POST /api/v1/emergencies`):**
  - Authenticated with `Authorization: Bearer <AI_ENGINE_TOKEN>` and `Idempotency-Key: ai-<source_event_id>`.
  - Payload strictly matches backend `EmergencyCreateIn` and `DetectionIn` (`extra="forbid"`): `source="ai_engine"`, `source_event_id`, `subject_user_id`, `occurred_at`, and `detection` (`timestamp`, `classification`, `confidence`, `risk_score`, `risk_level`, `events`, `model_version`).

## 3. End-to-End Emergency Workflow

1. **Registration & Login:** User creates an account (12–128 char password, Argon2id hashed) and receives JWT + refresh tokens. *(Note: Email verification endpoints `/api/v1/auth/verify-email` and `/api/v1/auth/resend-verification` are provisional in `frontend/` and not yet implemented in `backend/`.)*
2. **Profile, Contacts & Privacy:** User updates profile (`PUT /api/v1/users/me`), adds up to 10 trusted contacts (`POST /api/v1/contacts`), and grants explicit consents (`LIVE_LOCATION`, `EMERGENCY_NOTIFICATIONS`, `AUDIO_EVIDENCE`) via `POST /api/v1/privacy/consent`.
3. **Protection Mode:** Web companion arms protection state and displays honest status for Android background monitoring (`NOT CONNECTED` until Android app is built).
4. **Distress Detection & Risk Scoring:** AI engine preprocesses audio (spectral gating, VAD, Log-Mel + MFCC), classifies with `hushguard_cnn.onnx`, and evaluates `RiskAssessmentEngine`.
5. **Emergency Alert & Notifications:** When `should_alert=True` (`HIGH`/`CRITICAL` confirmed), `BackendEmergencyClient` submits to `POST /api/v1/emergencies`. Backend creates `Notification` rows for verified contact channels (`sms`, `email`) and user registered `push` devices—marking them `DISABLED` (`PROVIDER_UNCONFIGURED` / `CONTACT_UNVERIFIED`) when credentials or verification are absent.
6. **Live Location Sharing:** User posts GPS coordinates (`POST /api/v1/location`, gated on `LIVE_LOCATION` consent) and starts event-scoped sharing sessions (`POST /api/v1/location/sharing/start`) for verified contacts.
7. **Resolution & History:** User acknowledges or resolves/cancels (`POST /api/v1/emergencies/{id}/resolve`), automatically stopping active location sharing sessions and preserving the audit log and emergency history (`GET /api/v1/emergencies`).

## 4. Database & Environment Configuration

- **Schema & Migrations:** Managed by Alembic (`backend/alembic/versions/0001_initial_schema.py`) across 18 tables (`users`, `user_profiles`, `trusted_contacts`, `emergency_events`, `gps_locations`, `location_sharing_sessions`, `location_session_contacts`, `audio_evidence`, `device_registrations`, `notifications`, `notification_delivery_attempts`, `consent_records`, `privacy_settings`, `audit_logs`, `refresh_tokens`, `websocket_tickets`, `contact_verification_challenges`, `account_deletion_requests`).
- **Environment Template:** Copy `.env.integration.example` to `.env.integration` (never commit `.env` or secret keys). Generate independent 32-byte base64 keys for `AUDIO_ENCRYPTION_KEY` and `DEVICE_TOKEN_ENCRYPTION_KEY`.

## 5. Local Execution

### Option A: Docker Compose (when Docker Engine is installed & component PRs are merged)

```bash
cp .env.integration.example .env.integration
# Populate JWT_SECRET_KEY, AI_ENGINE_TOKEN, AUDIO_ENCRYPTION_KEY, DEVICE_TOKEN_ENCRYPTION_KEY
docker compose -f docker-compose.integration.yml --env-file .env.integration up --build
```

### Option B: Local Processes (Windows / macOS / Linux)

1. **PostgreSQL or SQLite (Backend `:8000`):**
   ```powershell
   cd backend
   python -m venv .venv
   .\.venv\Scripts\python.exe -m pip install -r requirements.txt
   # Set DATABASE_URL, JWT_SECRET_KEY, AI_ENGINE_TOKEN, CORS_ORIGINS=http://localhost:5173,http://127.0.0.1:5173 in backend/.env
   .\.venv\Scripts\python.exe -m alembic upgrade head
   .\.venv\Scripts\python.exe -m uvicorn app.main:app --host 0.0.0.0 --port 8000
   ```
2. **AI Acoustic Engine (`:8001`):**
   ```powershell
   cd ai-engine
   .\.venv\Scripts\python.exe -m pip install -r requirements.txt
   $env:PYTHONPATH = "src"
   .\.venv\Scripts\uvicorn.exe hushguard_ai.integration.api:create_app --factory --host 0.0.0.0 --port 8001
   ```
3. **Frontend (`:5173`):**
   ```powershell
   cd frontend
   copy .env.example .env   # VITE_API_BASE_URL=http://localhost:8000
   npm ci
   npm run dev
   ```
4. **Android Companion App:** Not yet available (`feature/android-background` contains only `README.md`).

## 6. Testing Instructions

```powershell
# 1. Cross-component integration suite (from repo root)
.\.venv\Scripts\python.exe -m pytest integration/tests -v

# 2. Backend unit & API tests
cd backend && .\.venv\Scripts\python.exe -m pytest -q

# 3. AI engine unit, ONNX & false-positive tests
cd ai-engine && .\.venv\Scripts\python.exe -m pytest tests -v

# 4. Frontend build & Vitest tests
cd frontend && npm run build && npm test
```

*(If testing before component PRs are merged into `main`, set `HUSHGUARD_BACKEND_DIR`, `HUSHGUARD_AI_ENGINE_DIR`, and `HUSHGUARD_FRONTEND_DIR` to the respective worktree paths.)*

## 7. Known Limitations & Unresolved Integration Gaps

1. **Missing Email Verification Routes in Backend:** `frontend/src/services/authService.ts` calls `POST /api/v1/auth/verify-email` and `POST /api/v1/auth/resend-verification`, which are absent in `backend/app/api/auth.py` (return `404`). Requires a coordinated API contract & backend PR.
2. **Frontend `CreateEmergencyRequest` Type Field:** `frontend/src/types/api.ts` includes optional `consent_record_id?: string` on `CreateEmergencyRequest`, whereas backend `EmergencyCreateIn` uses `extra="forbid"`. (`EmergencyAlertPage.tsx` currently omits `consent_record_id` at runtime, so manual SOS works, but the TypeScript interface should be cleaned up in a frontend PR.)
3. **Default CORS Port Mismatch:** `backend/.env.example` defaults `CORS_ORIGINS` to port `3000`, whereas Vite runs on `5173`. Always include `http://localhost:5173,http://127.0.0.1:5173` in `CORS_ORIGINS`.
4. **Android Companion Not Implemented:** Background microphone monitoring on Android cannot be validated until `android-app/` is implemented.
5. **AI Held-Out Accuracy:** `hushguard_cnn.onnx` achieved `0.6041` accuracy (`0.6192` Macro-F1) on 2,228 unseen test clips; it must never be used as a single-frame emergency trigger without the `RiskAssessmentEngine` temporal verification layer.
6. **External Notification Providers Unconfigured:** Live Twilio SMS, Firebase FCM push, and SMTP email delivery require deployment secrets and were verified only in safe-disable (`DISABLED` / `503 PROVIDER_UNCONFIGURED`) mode.
