# HushGuard – System Integration Test Report

**Branch:** `feature/integration-testing`  
**Inspection Date:** 2026-12-06  
**Integrated PR Branches (not merged):**
- PR #1 (`feature/premium-frontend` @ `1e50597`)
- PR #2 (`feature/backend-infrastructure` @ `add064b`)
- PR #3 (`feature/ai-acoustic-engine` @ `4d1df1d`)
- `feature/android-background` @ `64536f2` (contains `README.md` only)

---

## 1. Automated Test Execution Summary

| Suite | Command | Passed | Failed | Blocked / Notes |
| :--- | :--- | ---: | ---: | :--- |
| **Cross-Component Integration** (`integration/tests/`) | `.\.venv\Scripts\python.exe -m pytest integration/tests -v` | **11** | 0 | Runs against live FastAPI backend, Alembic-migrated SQLite DB, real `hushguard_cnn.onnx`, and real `frontend/src/services/*.ts` contract checks (`3.76s`). |
| **AI Acoustic Engine** (`ai-engine/tests/`) | `.\.venv\Scripts\python.exe -m pytest tests -v` | **27** | 0 | Real preprocessing, VAD, Mel/MFCC, CNN, ONNX parity (`3.81e-06` max logit diff, `1.0` top-1 agreement), false-positive scenarios, streaming, and FastAPI integration (`24.86s`). |
| **Backend API & Models** (`backend/tests/`) | `.\.venv\Scripts\python.exe -m pytest -q` | **20** | 0 | Required pinning `SQLAlchemy==2.0.38` inside test `.venv` because `SQLAlchemy 2.1.10`'s `_collections_cy` binary was blocked by Windows Smart App Control (`2.24s`). |
| **Frontend Build** (`frontend/`) | `npm run build` (`tsc -b && vite build`) | **PASS** | 0 | Built `dist/` cleanly (`362ms`). |
| **Frontend Unit Tests** (`frontend/`) | `npm test` (`vitest run`) | **5** | 0 | `src/test/app.test.tsx`: 5 passed (`3.89s`). |
| **Frontend Linter** (`frontend/`) | `npm run lint` (`oxlint`) | 0 | 0 | **Blocked by host OS:** Windows Application Control blocked `oxlint.win32-x64-msvc.node`. |
| **Docker Compose & PostgreSQL** | `docker --version` | 0 | 0 | **Blocked on host:** `docker` CLI is not installed on the test host (`CommandNotFoundException`). Backend Alembic `0001_initial` verified against SQLite (`alembic upgrade head`). |
| **Android Background Service** | Branch `feature/android-background` | 0 | 0 | **Not implemented:** Branch contains only `README.md` (`android-app/` does not exist yet). |

---

## 2. Detailed Cross-Component Integration Findings

### A. Verified Working End-to-End Flows
1. **Registration, Login & Argon2id Hashing:** `POST /api/v1/auth/register` validates 12–128 char passwords, hashes with Argon2id (`$argon2id$...` verified directly in SQLite `users` table), rejects duplicate emails (`409 EMAIL_EXISTS`), and issues JWT + refresh tokens.
2. **JWT Auth & Refresh Token Rotation:** Unauthenticated/invalid JWTs return `401`; `POST /api/v1/auth/refresh` rotates single-use refresh tokens and revokes the entire token family upon reuse (`401 TOKEN_REVOKED`).
3. **CORS Configuration:** Configured `CORS_ORIGINS=http://localhost:5173,http://127.0.0.1:5173,http://localhost:3000`; verified `OPTIONS /api/v1/auth/me` returns `Access-Control-Allow-Origin: http://localhost:5173`.
4. **Profile, Trusted Contacts & Privacy Consents:** `GET/PUT /api/v1/users/me`, `POST/PUT/DELETE /api/v1/contacts`, duplicate phone rejection (`409`), `PUT /api/v1/privacy/settings`, and `POST /api/v1/privacy/consent` (`LIVE_LOCATION`, `EMERGENCY_NOTIFICATIONS`, `AUDIO_EVIDENCE`) verified against SQLite DB.
5. **AES-256-GCM Audio Evidence Encryption:** Uploading a 2.0s WAV to `POST /api/v1/evidence/upload` stores non-RIFF ciphertext on disk and decrypts byte-for-byte on authorized `GET /api/v1/evidence/{id}?download=true`; cross-user access returns `404`.
6. **AI Engine (`hushguard_cnn.onnx`) → Backend Ingestion:**
   - Verified `HushGuardAIService` loads `ai-engine/models/hushguard_cnn.onnx` and analyzes waveforms and real ESC-50 fold-5 WAV files.
   - Verified `RiskAssessmentEngine` (`DETECT → VERIFY → ASSESS → ALERT`) suppresses isolated `shouting`, `laughing`, `door_slamming`, `sharp_impacts`, and `crying` without calling `POST /api/v1/emergencies`.
   - Verified sustained `screaming` alerts authenticate with `AI_ENGINE_TOKEN`, enforce `Idempotency-Key` (`201` create, `200` exact replay, `409 DUPLICATE_EVENT` conflicting replay), and reject bad tokens (`403`).
7. **Location, Emergency Resolution & WebSocket Tickets:**
   - `POST /api/v1/location` rejects writes without `LIVE_LOCATION` consent (`403 CONSENT_REQUIRED`), stores coordinates once consented, and blocks updates on terminal emergencies (`409`).
   - `POST /api/v1/auth/ws-ticket` + WebSocket subprotocol (`hushguard.v1`, `ticket.<secret>`) verified live for `/api/v1/ws/emergencies/{event_id}` and `/api/v1/ws/notifications`.
   - `POST /api/v1/emergencies/{id}/acknowledge` and `/resolve` transition state cleanly and persist in `GET /api/v1/emergencies` history and `audit_logs`.

### B. Discovered Cross-Component Contract Mismatches (Requires Component PR Coordination)

Per integration rules, `frontend/`, `backend/`, and `ai-engine/` were **not** overwritten. The following real integration mismatches were identified and must be addressed on their respective component branches:

1. **Missing Email Verification Endpoints (`404 Not Found`):**
   - `frontend/src/services/authService.ts` calls `POST /api/v1/auth/verify-email` and `POST /api/v1/auth/resend-verification`.
   - `backend/app/api/auth.py` does not implement either route (both return `404`), and `User.email_verified` remains `false`.
2. **`GET /api/v1/location/current` Response Wrapper Mismatch:**
   - `backend/docs/api-contract.md` specifies returning an unwrapped `Location` object when present or `{"location": null}` when absent, and `frontend/src/services/locationService.ts` implements that expectation.
   - `backend/app/api/location.py` (`current_location`) currently returns `{"location": location_json(location)}` even when a location exists (`test_04` observed `curr.json()["location"]["latitude"]`).
3. **Notification WebSocket Ticket `resource_id` Mismatch (`422`):**
   - `backend/app/schemas.py` (`WebSocketTicketIn`) requires `resource_id: UUID` even for `scope="notifications"` (and `auth.py` checks `str(payload.resource_id) == user.id`).
   - `frontend/src/services/wsService.ts` omits `resource_id` when `scope === "notifications"`, which causes `422 VALIDATION_ERROR`.
4. **Frontend `CreateEmergencyRequest` Unused Optional Field:**
   - `frontend/src/types/api.ts` includes `consent_record_id?: string`, while `backend/app/schemas.py` (`EmergencyCreateIn`) uses `extra="forbid"`. (`EmergencyAlertPage.tsx` omits `consent_record_id` at runtime, so manual SOS is unaffected unless a caller populates that field.)
5. **Default `CORS_ORIGINS` Port Mismatch:**
   - `backend/.env.example` defaults `CORS_ORIGINS` to port `3000`, omitting Vite's default port `5173`. Addressed in `.env.integration.example` and `docker-compose.integration.yml`.

---

## 3. Notification & Provider Verification

- **Twilio SMS:** Unconfigured (`TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`, `TWILIO_FROM_NUMBER` empty). Contact verification challenge returns `503 PROVIDER_UNCONFIGURED`; emergency notifications record `status="DISABLED"` (`error_code="CONTACT_UNVERIFIED"` / `"PROVIDER_UNCONFIGURED"`).
- **SMTP Email:** Unconfigured (`SMTP_HOST`, `SMTP_FROM_ADDRESS` empty). Safely disabled; no fake deliveries reported.
- **Firebase Cloud Messaging (FCM):** Unconfigured (`FIREBASE_CREDENTIALS_PATH` empty). `/api/v1/notifications/test` returns `503 PROVIDER_UNCONFIGURED`; push notifications record `DISABLED` (`PROVIDER_UNCONFIGURED` / `CONTACT_PUSH_UNSUPPORTED`).

---

## 4. Security Audit Summary

| Check | Result | Notes |
| :--- | :--- | :--- |
| Password hashing | **PASS** | Argon2id (`time_cost=3, memory_cost=65536, parallelism=2`), verified in SQLite `users.password_hash`. |
| JWT & token rotation | **PASS** | Short-lived HS256 access tokens, SHA-256 hashed single-use refresh tokens with reuse family revocation, one-use 60s WS tickets. |
| AI service authorization | **PASS** | Constant-time `hmac.compare_digest` on `AI_ENGINE_TOKEN`; write-only `ai_engine` scope; wrong token returns `403`; user JWT cannot spoof `subject_user_id`. |
| Input validation & strict schemas | **PASS** | Pydantic `ConfigDict(extra="forbid")` rejects unknown JSON fields; confidence/risk_score bounded `0..1`; E.164 & timestamp checks enforced. |
| Audio evidence encryption | **PASS** | AES-256-GCM with 12-byte random nonce (`AUDIO_ENCRYPTION_KEY`), verified ciphertext differs from WAV bytes and cross-user reads return `404`. |
| Location access control | **PASS** | Enforces `LIVE_LOCATION` consent (`403 CONSENT_REQUIRED`), verified contact membership for active sharing sessions, and automatic stop on emergency resolution. |
| Secrets hygiene | **PASS** | `.gitignore` excludes `.env`, `.env.integration`, `*.db`, and `.venv/`; only `.env.integration.example` placeholders are committed. |
| Rate limiting | **Verified in code** | `InMemoryRateLimitMiddleware` enabled by default (`settings.rate_limit_enabled=True`); disabled during integration test fixture run to avoid false 429s across sequential tests from localhost. |
