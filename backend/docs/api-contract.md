# HushGuard API Contract

**Version:** 1.0 (initial integration contract)  
**Status:** Ready for frontend and AI-engine integration  
**Base URL:** /api/v1  
**Transport:** HTTPS in deployed environments. JSON is used unless an endpoint specifies multipart or binary data.

This is the source of truth for the initial backend API surface. IDs are UUIDs, JSON property names are snake_case, and timestamps are RFC 3339 with an explicit offset. Responses use UTC timestamps ending in Z. The backend validates and stores acoustic results supplied by the AI engine; it does not infer, revise, or fabricate predictions.

## Shared conventions

### Authentication and authorization

Unless marked public, send Authorization: Bearer <access_token>. Access tokens are short-lived JWTs. Refresh tokens are opaque, rotated on use, and revocable. Never place either token in a URL.

- A user owns their profile, contacts, events, locations, evidence, devices, notifications, consent, and settings.
- An AI service uses a separately configured service JWT with detection:write. It may submit an event only for the subject_user_id in that request and cannot read user data.
- A scoped contact token, sent as a bearer token, is short-lived and bound to one verified contact and one event. It permits only explicitly documented acknowledge and active-location access.
- An operator has separately granted operational permissions. Ordinary users do not have operator privileges.

Owners can access their own resources. A trusted contact can access location only while verified, explicitly included in an active sharing session, and presenting an event-scoped token. Knowing a resource ID does not grant access.

### Common shapes

User:
~~~json
{"id":"uuid","email":"person@example.com","email_verified":false,"display_name":"Sam","created_at":"2026-12-06T10:30:00Z"}
~~~

Profile:
~~~json
{"display_name":"Sam","phone_number_e164":"+14155550123","locale":"en","timezone":"Asia/Kolkata","updated_at":"2026-12-06T10:30:00Z"}
~~~

Detection:
~~~json
{"timestamp":"2026-12-06T10:30:00Z","classification":"screaming","confidence":0.91,"risk_score":0.87,"risk_level":"HIGH","events":["screaming","agitated_speech"],"model_version":"1.0.0"}
~~~

Risk levels: NORMAL, LOW, ELEVATED, HIGH, CRITICAL. Emergency statuses: OPEN, ACKNOWLEDGED, RESOLVED, CANCELLED. Notification statuses: QUEUED, SENT, DELIVERED, FAILED, DISABLED.

### Errors, validation, and pagination

Errors use this envelope:
~~~json
{"error":{"code":"VALIDATION_ERROR","message":"One or more fields are invalid.","details":[{"field":"email","reason":"invalid_format"}],"request_id":"uuid"}}
~~~

Common status meanings: 400 malformed input or invalid state transition; 401 missing, invalid, expired, or revoked credential; 403 unauthorized action or missing consent; 404 absent or not visible to caller; 409 duplicate/conflicting operation; 413 upload too large; 415 unsupported media type; 422 field validation failure; 429 rate limited; 500 unexpected server error; 503 required dependency/provider unavailable or unconfigured. Hidden resources return 404 to avoid disclosing existence. Common codes include VALIDATION_ERROR, INVALID_CREDENTIALS, TOKEN_EXPIRED, TOKEN_REVOKED, FORBIDDEN, NOT_FOUND, DUPLICATE_EVENT, INVALID_STATE_TRANSITION, CONSENT_REQUIRED, RATE_LIMITED, and PROVIDER_UNCONFIGURED.

List endpoints accept page (default 1) and page_size (default 25, maximum 100), unless stated otherwise. Paged response: {"items":[],"page":1,"page_size":25,"total":0}.

Emails are normalized and at most 254 characters. Passwords are 12–128 characters, use a strength policy, and reject common/compromised values. Text is trimmed and length-limited. Latitude is -90..90, longitude -180..180, accuracy 0..10000 metres, confidence and risk_score 0..1. Timestamps more than 10 minutes in the future are rejected; detection timestamps older than 24 hours are rejected unless an operator policy permits them. Unknown JSON properties are rejected. Rate limits apply per account and source IP, with stricter limits on login, registration, uploads, and test notifications.

## Authentication

### POST /api/v1/auth/register
- **Purpose:** Create an account.
- **Authentication:** Public; rate limited.
- **Request JSON:** {"email":"person@example.com","password":"a-long-unique-password","display_name":"Sam"}
- **Response 201:** {"access_token":"jwt","refresh_token":"opaque-token","token_type":"Bearer","expires_in":900,"user":{"id":"uuid","email":"person@example.com","email_verified":false,"display_name":"Sam","created_at":"..."}}
- **Validation:** Valid normalized email; password policy above; display_name 1–80 characters.
- **Errors/statuses:** 409 EMAIL_EXISTS; 422 VALIDATION_ERROR; 429 RATE_LIMITED.

### POST /api/v1/auth/login
- **Purpose:** Authenticate and issue tokens.
- **Authentication:** Public; rate limited.
- **Request JSON:** {"email":"person@example.com","password":"..."}
- **Response 200:** Same token and user shape as register.
- **Validation:** Email and password required. Invalid credentials do not disclose which field failed.
- **Errors/statuses:** 401 INVALID_CREDENTIALS; 429 RATE_LIMITED.

### POST /api/v1/auth/refresh
- **Purpose:** Rotate a refresh token and issue a new access token.
- **Authentication:** Public route; valid refresh token required in body.
- **Request JSON:** {"refresh_token":"opaque-token"}
- **Response 200:** {"access_token":"jwt","refresh_token":"new-opaque-token","token_type":"Bearer","expires_in":900}
- **Validation:** Refresh token is single-use; reuse of a consumed token revokes its token family.
- **Errors/statuses:** 401 TOKEN_EXPIRED or TOKEN_REVOKED; 422 VALIDATION_ERROR.

### POST /api/v1/auth/logout
- **Purpose:** Revoke the presented refresh-token session.
- **Authentication:** User access token and matching refresh token.
- **Request JSON:** {"refresh_token":"opaque-token"}
- **Response:** 204 No Content.
- **Validation:** Revokes only the matching session/token family; access JWT expires naturally.
- **Errors/statuses:** 401; 404 for a token not owned by caller.

### GET /api/v1/auth/me
- **Purpose:** Return the authenticated account.
- **Authentication:** User bearer token.
- **Request:** None.
- **Response 200:** User shape above.
- **Validation:** None.
- **Errors/statuses:** 401.

### POST /api/v1/auth/verify-email
- **Purpose:** Verify the authenticated user's email with a one-time token delivered by email.
- **Authentication:** User bearer token for the same account that requested the email.
- **Request JSON:** {"token":"high-entropy-token-from-email"}
- **Response 200:** {"verified":true,"message":"Email verified."}; an already-verified account returns `verified: true` with an explanatory message.
- **Validation/security:** Tokens are generated from 32 random bytes, stored only as SHA-256 hashes, expire after 30 minutes, and are consumed atomically on use. A token is bound to its requesting user and cannot be reused. The raw token is never returned by the API.
- **Errors/statuses:** 401 for missing/expired authentication; 400 INVALID_VERIFICATION_TOKEN; 409 VERIFICATION_TOKEN_USED; 410 EMAIL_VERIFICATION_EXPIRED; 422; 429.

### POST /api/v1/auth/resend-verification
- **Purpose:** Request a verification email for the authenticated user's unverified account.
- **Authentication:** User bearer token.
- **Request:** No body.
- **Response 202:** {"status":"sent","message":"Verification email sent."} only after SMTP accepts the message. The API response never contains the token.
- **Validation/security:** SMTP must be configured. Previous unused tokens are invalidated when a new token is issued. Requests have an account cooldown of 60 seconds and an IP rate limit of three per minute. Delivery failures return an error instead of a success response.
- **Errors/statuses:** 401, 409 EMAIL_ALREADY_VERIFIED, 429 RATE_LIMITED, 503 PROVIDER_UNCONFIGURED or EMAIL_DELIVERY_FAILED.

### POST /api/v1/auth/ws-ticket
- **Purpose:** Issue a one-use WebSocket credential without putting a JWT in a URL.
- **Authentication:** User bearer token.
- **Request JSON:** {"scope":"emergency","resource_id":"uuid"}; scope is emergency, location, or notifications. Notifications may omit `resource_id`; emergency and location require it.
- **Response 201:** {"ticket":"single-use-secret","expires_at":"2026-12-06T10:31:00Z"}
- **Validation:** Emergency/location resources must be accessible for the selected scope. Notification tickets bind their resource to the authenticated user's ID; a supplied ID must match that identity. Ticket expires in 60 seconds and is consumed by one connection.
- **Errors/statuses:** 401, 403, 404, 422, 429.

## User profile

### GET /api/v1/users/me
- **Purpose:** Read the caller's profile.
- **Authentication:** User bearer token.
- **Request:** None.
- **Response 200:** Profile shape above; unset phone is null.
- **Validation:** None.
- **Errors/statuses:** 401.

### PUT /api/v1/users/me
- **Purpose:** Update profile fields.
- **Authentication:** User bearer token.
- **Request JSON:** {"display_name":"Sam","phone_number_e164":"+14155550123","locale":"en","timezone":"Asia/Kolkata"}
- **Response 200:** Updated Profile.
- **Validation:** At least one field; display_name 1–80; phone E.164 or null; locale 2–16; timezone must be a recognized IANA zone. Omitted fields remain unchanged.
- **Errors/statuses:** 401, 422, 429.

### DELETE /api/v1/users/me
- **Purpose:** Request account deletion and revoke active sessions.
- **Authentication:** User bearer token; recent re-authentication within 5 minutes.
- **Request JSON:** {"password":"current-password","confirmation":"DELETE"}
- **Response 202:** {"status":"deletion_scheduled","requested_at":"2026-12-06T10:30:00Z","purge_after":"2027-01-05T10:30:00Z"}
- **Validation:** Exact confirmation string. Account is locked immediately. Personal data and encrypted evidence are purged within 30 days except records required by law or security audit policy.
- **Errors/statuses:** 401, 403, 422, 429.

## Trusted contacts

Contacts are verified out of band before receiving SMS or push alerts. These CRUD routes do not perform verification.

### GET /api/v1/contacts
- **Purpose:** List the caller's trusted contacts.
- **Authentication:** User bearer token.
- **Request:** None; pagination supported.
- **Response 200:** Paged list of {"id":"uuid","display_name":"Alex","phone_number_e164":"+14155550124","email":"alex@example.com","relationship":"friend","notification_channels":["sms"],"verified_channels":[],"created_at":"..."}.
- **Validation:** None.
- **Errors/statuses:** 401.

### POST /api/v1/contacts
- **Purpose:** Add a trusted contact.
- **Authentication:** User bearer token.
- **Request JSON:** {"display_name":"Alex","phone_number_e164":"+14155550124","email":"alex@example.com","relationship":"friend","notification_channels":["sms","push"]}
- **Response 201:** Contact shape above; verified_channels initially empty.
- **Validation:** At least one phone/email; name 1–80; relationship max 40; channels are sms, email, push; sms requires a phone and email requires an email; maximum 10 contacts per user; no duplicate normalized phone/email per owner. Push to a trusted contact is DISABLED until contact-linked devices are supported; push to the user's own devices is supported by device registration.
- **Errors/statuses:** 401, 409, 422, 429.

### PUT /api/v1/contacts/{contact_id}
- **Purpose:** Replace editable contact details.
- **Authentication:** User bearer token; owner only.
- **Request JSON:** Same fields as POST.
- **Response 200:** Updated Contact.
- **Validation:** Same as POST. Changing a phone, email, or notification channels clears verification, revokes that contact's active shares and old action links, and disables queued messages to the previous configuration.
- **Errors/statuses:** 401, 404, 409, 422.

### POST /api/v1/contacts/{contact_id}/verification-challenge
- **Purpose:** Send a one-time code to a contact's selected channel.
- **Authentication:** User bearer token; contact owner only.
- **Request JSON:** {"channel":"sms"}; channel is sms or email.
- **Response 202:** {"status":"sent","channel":"sms","expires_at":"..."} only after provider acceptance. The code is never returned by the API.
- **Validation:** The contact has the selected address and has enabled that channel. Code expires in 10 minutes, is single-use, and allows at most five attempts.
- **Errors/statuses:** 401, 404, 422, 429, 503 PROVIDER_UNCONFIGURED or PROVIDER_UNAVAILABLE.

### POST /api/v1/contacts/{contact_id}/verify
- **Purpose:** Verify a trusted contact channel.
- **Authentication:** User bearer token; contact owner only.
- **Request JSON:** {"channel":"sms","code":"123456"}
- **Response 200:** Updated Contact shape.
- **Validation:** Six numeric digits; latest unexpired challenge for this contact/channel; maximum five attempts.
- **Errors/statuses:** 400 INVALID_VERIFICATION_CODE or VERIFICATION_EXPIRED; 401, 404, 422.

### DELETE /api/v1/contacts/{contact_id}
- **Purpose:** Remove a contact and revoke contact-scoped access.
- **Authentication:** User bearer token; owner only.
- **Request:** None.
- **Response:** 204 No Content.
- **Validation:** Active shares and queued messages are revoked for this contact.
- **Errors/statuses:** 401, 404.

## Emergency events

The backend stores supplied detections; it does not infer or rescore them. Notification jobs are created from owner policy, consent, verified contact configuration, and active user device registrations. A stored event does not imply an external alert was delivered. SMS/email alerts go to verified contacts; Firebase push alerts go to the owner's registered devices.

Emergency shape:
~~~json
{"id":"uuid","owner_id":"uuid","source":"ai_engine","source_event_id":"uuid","occurred_at":"2026-12-06T10:30:00Z","status":"OPEN","detection":{"timestamp":"2026-12-06T10:30:00Z","classification":"screaming","confidence":0.91,"risk_score":0.87,"risk_level":"HIGH","events":["screaming"],"model_version":"1.0.0"},"location":null,"created_at":"2026-12-06T10:30:01Z","notification_summary":{"queued":0,"disabled":0,"failed":0}}
~~~

### POST /api/v1/emergencies
- **Purpose:** Ingest and persist a detection-backed emergency.
- **Authentication:** User bearer token for mobile source; configured `AI_ENGINE_TOKEN` bearer credential for ai_engine ingestion (write-only event scope).
- **Request JSON:** {"source":"ai_engine","source_event_id":"uuid","subject_user_id":"uuid","occurred_at":"2026-12-06T10:30:00Z","detection":{"timestamp":"2026-12-06T10:30:00Z","classification":"screaming","confidence":0.91,"risk_score":0.87,"risk_level":"HIGH","events":["screaming"],"model_version":"1.0.0"},"location":{"latitude":37.7749,"longitude":-122.4194,"accuracy_m":12.0,"recorded_at":"2026-12-06T10:30:00Z"},"consent_record_id":"uuid"}
- **Response 201:** Emergency shape above. Notification summary reflects persisted queue outcomes only.
- **Validation:** Idempotency-Key header required, 1–128 safe ASCII characters; source_event_id UUID; subject_user_id required only for AI service and forbidden for users; timestamps follow shared rules; classification 1–80; confidence/risk_score 0..1; risk_level enum; events array 1–20 strings of 1–80 characters; model_version 1–64. Location is optional and range-checked; including coordinates requires current LIVE_LOCATION consent. Optional `consent_record_id` is a UUID that must identify that owner's current granted LIVE_LOCATION consent and may only be sent with `location`; if omitted, the backend checks the latest consent. Unknown fields remain rejected. Audio evidence uses the separate upload endpoint.
- **Errors/statuses:** 200 with existing event for exact replay; 401, 403, 409 DUPLICATE_EVENT for conflicting replay, 422, 429, 503 for storage unavailable.

### GET /api/v1/emergencies
- **Purpose:** List visible events.
- **Authentication:** User bearer token; scoped contact token only for its permitted active event.
- **Request:** Query status, risk_level, from, to, page, page_size.
- **Response 200:** Paged Emergency list; contact response is limited to fields authorized by active share.
- **Validation:** Valid enums; RFC 3339 timestamps with UTC offsets; from <= to; maximum range 90 days; query timestamps are limited to the recent 90-day history window.
- **Errors/statuses:** 401, 403, 422.

### GET /api/v1/emergencies/{event_id}
- **Purpose:** Read one event.
- **Authentication:** Owner bearer token or matching scoped contact token while authorized.
- **Request:** None.
- **Response 200:** Emergency shape.
- **Validation:** event_id UUID.
- **Errors/statuses:** 401, 404.

### PATCH /api/v1/emergencies/{event_id}/status
- **Purpose:** Cancel an event that should not proceed.
- **Authentication:** Owner bearer token.
- **Request JSON:** {"status":"CANCELLED","reason":"False alarm"}
- **Response 200:** Updated Emergency.
- **Validation:** Only CANCELLED is accepted here; current status must be OPEN or ACKNOWLEDGED; reason 1–240 characters. Terminal events cannot reopen.
- **Errors/statuses:** 401, 404, 409 INVALID_STATE_TRANSITION, 422.

### POST /api/v1/emergencies/{event_id}/acknowledge
- **Purpose:** Record owner/contact acknowledgement.
- **Authentication:** Owner bearer token or matching contact action token.
- **Request JSON:** {"message":"I am calling now"} (optional; max 240 characters).
- **Response 200:** {"event_id":"uuid","status":"ACKNOWLEDGED","acknowledged_at":"2026-12-06T10:31:00Z","acknowledged_by":{"type":"contact","contact_id":"uuid"}}
- **Validation:** Event must be OPEN or ACKNOWLEDGED; duplicate acknowledgement is idempotent.
- **Errors/statuses:** 401, 403, 404, 409, 422.

### POST /api/v1/emergencies/{event_id}/resolve
- **Purpose:** Resolve/cancel an event and stop its location sharing.
- **Authentication:** Event owner.
- **Request JSON:** {"resolution":"RESOLVED","reason":"Reached safety"}; resolution is RESOLVED or CANCELLED.
- **Response 200:** Updated Emergency.
- **Validation:** Reason 1–240 characters; event must be non-terminal. Resolution revokes event-scoped location access.
- **Errors/statuses:** 401, 403, 404, 409, 422.

## GPS and location sharing

Location is private by default. Coordinates are visible to the owner and, only during an active share, verified contacts explicitly granted access. Google Maps URLs appear only in authorized responses.

### POST /api/v1/location
- **Purpose:** Store a location update from the caller's device.
- **Authentication:** User bearer token.
- **Request JSON:** {"latitude":37.7749,"longitude":-122.4194,"accuracy_m":12.0,"recorded_at":"2026-12-06T10:30:00Z","event_id":"uuid","sharing_session_id":"uuid"}
- **Response 201:** {"id":"uuid","latitude":37.7749,"longitude":-122.4194,"accuracy_m":12.0,"recorded_at":"...","maps_url":"https://www.google.com/maps?q=37.7749,-122.4194"}
- **Validation:** Coordinate/accuracy ranges above; recorded_at no more than 10 minutes future and no older than 24 hours; referenced event/session must belong to caller and be active. Current LIVE_LOCATION consent is required.
- **Errors/statuses:** 401, 403 CONSENT_REQUIRED, 404, 422, 429.

### GET /api/v1/location/current
- **Purpose:** Read latest location.
- **Authentication:** User bearer token; or matching scoped contact token with active share and event_id.
- **Request:** Optional event_id query (required for contact).
- **Response 200:** An unwrapped LocationPoint when one exists, for example {"id":"uuid","latitude":37.7749,"longitude":-122.4194,"accuracy_m":12.0,"recorded_at":"2026-12-06T10:30:00Z","maps_url":"https://www.google.com/maps?q=37.7749,-122.4194"}; {"location":null} when none exists.
- **Validation:** event_id is UUID when supplied.
- **Errors/statuses:** 401, 403, 404.

### GET /api/v1/location/history
- **Purpose:** Read owner location history.
- **Authentication:** User bearer token; contacts cannot read history.
- **Request:** Query from, to, optional event_id, page, page_size.
- **Response 200:** Paged list of Location shapes.
- **Validation:** RFC 3339 timestamps with UTC offsets; from <= to; max 30-day range; results also obey the caller's configured retention window; event belongs to caller.
- **Errors/statuses:** 401, 404, 422.

### POST /api/v1/location/sharing/start
- **Purpose:** Share live location for an active emergency with selected verified contacts.
- **Authentication:** User bearer token.
- **Request JSON:** {"event_id":"uuid","contact_ids":["uuid"],"expires_in_seconds":3600}
- **Response 201:** {"id":"uuid","event_id":"uuid","contact_ids":["uuid"],"started_at":"...","expires_at":"...","status":"ACTIVE","notification_summary":{"queued":1,"disabled":0,"failed":0}}
- **Validation:** Event is owned and non-terminal; 1–10 verified contacts belong to owner; expiry 60–86400 seconds; current LIVE_LOCATION consent required.
- **Delivery:** A contact invite includes a short-lived action link only after SMS/email delivery is queued. `notification_summary` reports persisted outcomes; unavailable providers or unsupported contact push are counted as disabled.
- **Errors/statuses:** 401, 403 CONSENT_REQUIRED, 404, 409, 422.

### POST /api/v1/location/sharing/stop
- **Purpose:** Revoke a sharing session.
- **Authentication:** User bearer token; owner only.
- **Request JSON:** {"session_id":"uuid"}
- **Response 200:** {"id":"uuid","status":"STOPPED","stopped_at":"2026-12-06T10:35:00Z"}
- **Validation:** Session belongs to caller; repeat stop is idempotent.
- **Errors/statuses:** 401, 404.

## Audio evidence

Audio is opt-in, short, event-linked, and AES-256-GCM encrypted before durable storage. Keys come from configured secret/KMS material, never source code. No continuous audio is stored.

### POST /api/v1/evidence/upload
- **Purpose:** Upload short encrypted evidence.
- **Authentication:** User bearer token; event owner only.
- **Request:** Multipart fields event_id (UUID), consent_record_id (UUID), captured_at (RFC 3339), duration_seconds (number), file (audio bytes).
- **Response 201:** {"id":"uuid","event_id":"uuid","content_type":"audio/webm","size_bytes":123456,"duration_seconds":8.2,"captured_at":"...","expires_at":"...","encrypted":true,"created_at":"..."}
- **Validation:** Duration 1–30 seconds; maximum 15 MiB; types audio/wav, audio/mpeg, audio/mp4, audio/webm; nonempty file; current AUDIO_EVIDENCE consent and owned event required.
- **Errors/statuses:** 401, 403 CONSENT_REQUIRED, 404, 413, 415, 422, 429, 503 if encryption/storage unavailable.

### GET /api/v1/evidence/{evidence_id}
- **Purpose:** Read metadata or download/decrypt a clip.
- **Authentication:** User bearer token; owner only. Every access is audited.
- **Request:** Default returns JSON metadata; ?download=true returns decrypted bytes with stored Content-Type and attachment disposition.
- **Response 200:** Evidence metadata shape above, or binary audio for download=true. Decryption failure returns no partial plaintext.
- **Validation:** evidence_id UUID; evidence is not expired or deleted.
- **Errors/statuses:** 401, 404, 410 expired, 503 encryption key unavailable.

### DELETE /api/v1/evidence/{evidence_id}
- **Purpose:** Delete evidence and its encryption material/metadata.
- **Authentication:** User bearer token; owner only.
- **Request:** None.
- **Response:** 204 No Content.
- **Validation:** Idempotent; security audit retains only non-content metadata.
- **Errors/statuses:** 401, 404.

## Notifications

Providers require environment-managed credentials. Missing/invalid setup is explicitly DISABLED or PROVIDER_UNCONFIGURED; the API never reports an unsent message as sent. Delivery attempts are persisted with sanitized provider responses. Secrets and full device tokens are never returned. Push is supported for a user's registered device; trusted-contact push is DISABLED with `CONTACT_PUSH_UNSUPPORTED` because contacts do not own device registrations in this API.

### POST /api/v1/notifications/register-device
- **Purpose:** Register or refresh a push token.
- **Authentication:** User bearer token.
- **Request JSON:** {"platform":"ios","device_token":"provider-token","device_id":"client-generated-uuid"}
- **Response 201:** {"id":"uuid","platform":"ios","active":true,"created_at":"..."}
- **Validation:** Platform ios/android/web; token 1–4096 characters; device_id UUID; one active token per user/device_id; token is protected at rest.
- **Errors/statuses:** 401, 409, 422, 429, 503 ENCRYPTION_UNAVAILABLE if DEVICE_TOKEN_ENCRYPTION_KEY is missing or invalid.

### GET /api/v1/notifications
- **Purpose:** List caller's notifications.
- **Authentication:** User bearer token.
- **Request:** Optional status, since, page, page_size.
- **Response 200:** Paged list of {"id":"uuid","event_id":"uuid","channel":"push","status":"QUEUED","created_at":"...","updated_at":"..."}.
- **Validation:** Valid status and RFC 3339 since.
- **Errors/statuses:** 401, 422.

### GET /api/v1/notifications/{notification_id}
- **Purpose:** Read one notification and delivery state.
- **Authentication:** User bearer token; recipient owner only.
- **Request:** None.
- **Response 200:** Notification shape plus attempts: [{"attempted_at":"...","status":"FAILED","provider":"fcm","provider_message_id":null,"error_code":"..."}]. Provider errors are sanitized.
- **Validation:** notification_id UUID.
- **Errors/statuses:** 401, 404.

### POST /api/v1/notifications/test
- **Purpose:** Send a test push to one caller-owned device.
- **Authentication:** User bearer token; rate limited.
- **Request JSON:** {"device_registration_id":"uuid"}
- **Response 202:** {"status":"QUEUED","notification_id":"uuid"} only after successful queueing.
- **Validation:** Device belongs to caller and is active. Tests push only; does not contact trusted contacts.
- **Errors/statuses:** 401, 404, 422, 429, 503 PROVIDER_UNCONFIGURED when FCM is absent or invalid.

## Privacy and consent

### GET /api/v1/privacy/settings
- **Purpose:** Read privacy and retention preferences.
- **Authentication:** User bearer token.
- **Request:** None.
- **Response 200:** {"audio_retention_days":7,"location_history_retention_days":7,"updated_at":"..."}
- **Validation:** None.
- **Errors/statuses:** 401.

### PUT /api/v1/privacy/settings
- **Purpose:** Update retention preferences.
- **Authentication:** User bearer token.
- **Request JSON:** {"audio_retention_days":7,"location_history_retention_days":7}
- **Response 200:** Updated settings.
- **Validation:** Both fields required; integers 0–30. The new limits apply immediately to API reads and delete already expired data. Run `scripts/cleanup_retention.py` daily to purge expired files and remaining eligible rows; security audit metadata has separate retention.
- **Errors/statuses:** 401, 422.

### GET /api/v1/privacy/consent
- **Purpose:** Read latest consent state and policy versions.
- **Authentication:** User bearer token.
- **Request:** None.
- **Response 200:** {"items":[{"consent_type":"AUDIO_EVIDENCE","granted":false,"policy_version":"1.0","recorded_at":"...","revoked_at":null}]}
- **Validation:** None.
- **Errors/statuses:** 401.

### POST /api/v1/privacy/consent
- **Purpose:** Append a consent grant or revocation.
- **Authentication:** User bearer token.
- **Request JSON:** {"consent_type":"AUDIO_EVIDENCE","granted":true,"policy_version":"1.0","source":"mobile_app"}
- **Response 201:** {"id":"uuid","consent_type":"AUDIO_EVIDENCE","granted":true,"policy_version":"1.0","recorded_at":"..."}
- **Validation:** Types AUDIO_EVIDENCE, LIVE_LOCATION, EMERGENCY_NOTIFICATIONS, PRIVACY_ANALYTICS; source mobile_app or web. Revoking audio blocks future uploads and schedules eligible evidence deletion; revoking location stops active sessions.
- **Errors/statuses:** 401, 422.

## Health and system status

### GET /health
- **Purpose:** Liveness probe.
- **Authentication:** Public.
- **Request:** None.
- **Response 200:** {"status":"ok"}.
- **Validation:** None.
- **Errors/statuses:** 503 when process cannot serve requests; no dependency details are exposed.

### GET /api/v1/system/status
- **Purpose:** Read redacted operational readiness.
- **Authentication:** Operator/service role with ops:read.
- **Request:** None.
- **Response 200:** {"status":"ready","database":"ok","notifications":{"sms":"configured","push":"disabled","email":"disabled"},"encryption":"configured","version":"1.0.0"}. Configuration state only; no secrets or account data.
- **Validation:** None.
- **Errors/statuses:** 401, 403, 503 when required database/encryption dependency is unavailable.

## WebSocket channels

Use WSS in deployed environments. First call POST /api/v1/auth/ws-ticket with a bearer token. Then connect using subprotocols hushguard.v1 and ticket.<single-use-secret>. Tickets are one-use, expire after 60 seconds, and are bound to principal, resource, and scope. Never put access or refresh tokens in query parameters. Invalid/expired connections close with 4401; forbidden resources with 4403; revoked/expired sessions with 4408.

### WSS /api/v1/ws/emergencies/{event_id}
- **Purpose:** Stream status and acknowledgement changes for one event.
- **Authentication:** One-use emergency-scoped ticket for owner or authorized contact.
- **Client messages:** {"type":"ping"}.
- **Server messages:** {"type":"emergency.updated","event_id":"uuid","status":"OPEN"}, {"type":"notification.updated","notification_id":"uuid","status":"DELIVERED"}, or {"type":"pong"}.
- **Validation/authorization:** Event checked at connection and for each subscription; contact access ends when event/share is revoked.

### WSS /api/v1/ws/location/{session_id}
- **Purpose:** Stream new location points in one active sharing session.
- **Authentication:** One-use location ticket; owner or included verified contact.
- **Client messages:** Ping only; submit location using POST /api/v1/location.
- **Server messages:** {"type":"location.updated","event_id":"uuid","latitude":37.7749,"longitude":-122.4194,"accuracy_m":12.0,"recorded_at":"...","maps_url":"..."}.
- **Validation/authorization:** Session must remain active and include principal; no location is broadcast outside it.

### WSS /api/v1/ws/notifications
- **Purpose:** Stream caller's notification status changes.
- **Authentication:** One-use notification-scoped ticket for notification owner.
- **Client messages:** Ping only.
- **Server messages:** {"type":"notification.updated","notification_id":"uuid","status":"DELIVERED","updated_at":"..."}.
- **Validation/authorization:** Notifications are filtered by owner on every subscription.

## Integration and operational notes

- The AI engine submits the Detection shape using its service credential and stable source_event_id plus Idempotency-Key. A schema change requires a versioned and coordinated contract update.
- SMS, push, and optional email use provider adapters and environment credentials. Missing credentials produce a disabled/unconfigured result, never a false success.
- Audio is never continuously recorded or retained. Short evidence is consent-gated, AES-256-GCM encrypted, access-logged, and expired/deleted per retention settings.
- Location is private, retention-limited, and not publicly accessible. Sharing is event-scoped and ends on stop, expiry, contact removal, consent revocation, or event resolution.
- Additive optional response fields are permitted. Breaking changes require a new API version or a coordinated contract update.
