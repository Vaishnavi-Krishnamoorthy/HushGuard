# HushGuard Backend

FastAPI service for HushGuard authentication, emergency event storage, GPS sharing, privacy controls, audio evidence, and notification-provider adapters. The frontend/API agreement is in docs/api-contract.md.

## Requirements

- Python 3.11 or newer
- PostgreSQL 14 or newer for deployments (SQLite is supported for tests and local quick starts)
- Docker Compose is optional

## Local setup

From the backend directory:

1. Create and activate a virtual environment.
2. Install dependencies with python -m pip install -r requirements.txt.
3. Copy .env.example to .env and set a unique JWT_SECRET_KEY. Keep real credentials and encryption keys out of Git.
4. For a SQLite quick start, set DATABASE_URL in `.env` to `sqlite:///./hushguard.db`. For PostgreSQL, point DATABASE_URL at a running PostgreSQL 14+ service. The included Compose setup starts both PostgreSQL and the API.
5. Run migrations with alembic upgrade head.
6. Start the API with uvicorn app.main:app --reload.

The local API is available at http://127.0.0.1:8000, OpenAPI docs at /docs, liveness at /health. Run the migration before starting the API.

## Docker

Copy .env.example to .env, set JWT_SECRET_KEY and the keys for features you intend to use, then run docker compose up --build. Compose starts PostgreSQL, migrates the schema, and serves the API on port 8000. Compose credentials are for local development only.

## Database and migrations

The normalized schema contains users, user_profiles, trusted_contacts, emergency_events, gps_locations, location_sharing_sessions, location_session_contacts, audio_evidence, device_registrations, notifications, notification_delivery_attempts, consent_records, privacy_settings, audit_logs, refresh_tokens, email_verification_tokens, websocket_tickets, contact_verification_challenges, and account_deletion_requests. Foreign keys, unique constraints, status/range checks, and indexes are declared in SQLAlchemy models. Alembic owns schema changes; do not use create_all in deployed startup.

Apply new migrations with alembic upgrade head; inspect revisions with alembic history. Run scripts/cleanup_retention.py daily to purge expired evidence, old location history, and accounts whose 30-day deletion delay has elapsed.

## API and tests

- Contract: docs/api-contract.md
- Interactive API: /docs
- Run tests: pytest -q

Tests use an isolated in-memory SQLite database and do not send provider messages. Contact-verification and notification delivery require configured providers.

## External integrations

- **AI engine:** Set AI_ENGINE_TOKEN to a high-entropy service secret. Send a Bearer token and structured Detection payload to POST /api/v1/emergencies. Use a stable source_event_id and Idempotency-Key. This backend stores submitted values; it does not run an AI model.
- **SMS:** Configure TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN, and TWILIO_FROM_NUMBER. SMS is disabled unless all are present.
- **Push:** Set FIREBASE_CREDENTIALS_PATH to a mounted Firebase service-account file and set DEVICE_TOKEN_ENCRYPTION_KEY. Emergency push alerts go to the user's registered devices when notification consent is granted. Push-token invalidation is handled when FCM reports an unregistered token. Trusted-contact push is reported disabled until contacts can register their own devices.
- **Email:** Configure SMTP_HOST and SMTP_FROM_ADDRESS; add SMTP_USERNAME and SMTP_PASSWORD when the relay requires login. Email verification uses 30-minute, single-use links; configure FRONTEND_BASE_URL for deployed links and keep it on HTTPS in production.
- **Audio:** Generate a dedicated 32-byte AES key and base64 encode it into AUDIO_ENCRYPTION_KEY. Without it, evidence upload and decryption return an explicit unavailable response. Files are encrypted with AES-256-GCM before storage.
- **GPS:** The mobile app submits coordinates to POST /api/v1/location. No external GPS provider is called; sharing is private and event-scoped.

Optional providers report disabled/unconfigured status when credentials are missing. Provider credentials are loaded only from environment configuration.

## Security and privacy

Passwords are Argon2id hashed. Access JWTs expire after 15 minutes by default; refresh tokens are one-time rotated, hashed in storage, and revocable. Users can access only their own records. AI service credentials have write-only event ingestion scope. Contact action credentials are signed, short-lived, and bound to a contact/event. WebSocket tickets are one-use and expire after 60 seconds.

Audio requires explicit consent, is limited to 30 seconds and 15 MiB, has its format and duration checked, is encrypted at rest with AES-256-GCM, and is access-logged. It is never continuously recorded. GPS writes and live sharing require LIVE_LOCATION consent. Contact location access requires an active sharing session and verified contact membership. Rate limiting is enabled by default.

Production deployments must use TLS, managed secret storage, private PostgreSQL networking, an encrypted durable object store, a shared rate-limit store, and a durable background job queue. The included file storage and in-memory WebSocket/rate-limit managers are single-host defaults suitable for local setup; multi-replica scaling requires shared infrastructure. External provider delivery was not exercised as part of this repository work.
