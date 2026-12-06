# HushGuard database schema

All primary keys are UUID strings. Timestamps use timezone-aware columns and are written in UTC. Personal data is limited to account email/name, optional profile phone, and trusted contact channels.

| Table | Purpose and relationships |
| --- | --- |
| users | Login identity, password hash, role and account lifecycle. Parent of profiles, contacts, events, locations, settings, consent, devices, notifications, audit, and token records. |
| user_profiles | One-to-one optional phone/locale/timezone for a user. Cascades with user. |
| trusted_contacts | User-owned alert recipients and channel verification state. `auth_version` invalidates old contact action links after endpoint/channel changes. Cascades with owner. |
| emergency_events | Detection supplied by the mobile client or AI service, event lifecycle, risk level, source idempotency key, and request fingerprint. Cascades with owner. |
| gps_locations | Time-stamped coordinates, optional event and sharing session. Cascades with owner/event; session reference is set null when the session is removed. |
| location_sharing_sessions | Event-bound, expiring location access window. Cascades with owner/event. |
| location_session_contacts | Join table limiting one active session to selected contacts. Cascades with session/contact. |
| audio_evidence | Encrypted file metadata and retention deadline; no plaintext audio in the database. Cascades with owner/event; references granted consent. |
| device_registrations | Protected push token per user/device; cascades with user. |
| notifications | Per-recipient/channel status and event/contact/device links. Cascades with owner. |
| notification_delivery_attempts | Provider result history, sanitized errors and message IDs. Cascades with notification. |
| consent_records | Append-only user consent grants/revocations with policy version and source. Cascades with user. |
| privacy_settings | One-to-one evidence/location retention choices. Cascades with user. |
| audit_logs | Resource access/change audit trail; actor becomes null if account is removed. |
| refresh_tokens | Hashed one-use refresh credentials and revocation families. Cascades with user. |
| email_verification_tokens | One current SHA-256 hash per user for a high-entropy, single-use verification token, with expiry and consumption timestamps. Cascades with user. |
| websocket_tickets | One-use scoped WebSocket credentials, including the contact authorization version when relevant; cascades with user/contact. |
| contact_verification_challenges | Hashed one-time verification codes and expiry/attempt counts. Cascades with contact. |
| account_deletion_requests | Delayed deletion schedule; user link is set null after purge. |

Unique constraints prevent duplicate account email, duplicate owner/contact phone or email, duplicate source event IDs per owner/source, duplicate emergency idempotency keys per owner, duplicate user/device registrations, duplicate contact membership per sharing session, and duplicate verification token hashes or user records. Indexes support owner timelines, event status/risk views, location history, expiry cleanup, notification history, consent lookup, and delivery-attempt lookup.
