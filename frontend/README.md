# HushGuard — Personal Safety Frontend

Privacy-first, obsidian-and-crimson React + TypeScript frontend for the **HushGuard** personal safety platform.

## Tech Stack

- **React 19** + **TypeScript** + **Vite**
- **Tailwind CSS v4** (`@tailwindcss/vite`)
- **Framer Motion** (subtle, reduced-motion-aware transitions)
- **React Router v7** (protected private routes + public onboarding)
- **Axios** (modular API service layer with single-flight refresh token rotation)
- **Lucide React** (vector iconography)
- **Leaflet** (CartoDB Dark Matter live GPS & accuracy map, zero hardcoded coordinates)
- **Vitest + React Testing Library** (automated component, routing, and security tests)

## Project Structure

```text
frontend/
├── public/
│   └── hushguard-shield.svg
├── src/
│   ├── assets/
│   ├── components/
│   │   ├── common/          # GlassCard, StatusBadge, LoadingState, EmptyState, ErrorBanner, PermissionNoticeModal
│   │   └── map/             # LiveSafetyMap (Leaflet)
│   ├── context/             # AuthContext, ProtectionContext
│   ├── hooks/               # useAuth, useProtection, useWebSocketChannel
│   ├── layouts/             # PublicLayout, AppLayout
│   ├── pages/               # All 12 safety, auth, dashboard, map, and settings pages
│   ├── routes/              # ProtectedRoute, AppRouter
│   ├── services/            # Modular Axios + WebSocket API clients
│   ├── styles/              # Tailwind v4 theme tokens & Leaflet dark overrides
│   ├── test/                # Vitest setup & integration/unit tests
│   ├── types/               # API TypeScript interfaces aligned with backend/docs/api-contract.md
│   └── utils/               # Formatters, error parsers, field validators
├── .env.example
├── index.html
├── package.json
└── README.md
```

## Implemented Pages (12)

1. **Landing Page** (`/`) — Platform overview, response architecture, and entry points
2. **Registration Page** (`/register`) — Account creation with 12–128 char password validation
3. **Login Page** (`/login`) — Secure authentication with session restoration
4. **Email Verification Page** (`/verify-email`) — Live `email_verified` status check and authenticated one-time token verification
5. **Main Dashboard** (`/dashboard`) — Protection status, permissions, trusted contacts, recent emergencies, and notification delivery status
6. **Protection Mode** (`/protection`) — Interactive arming/disarming, explicit microphone/location permission requests, honest Android/AI connectivity indicators, and one-click **Stop Protection**
7. **Emergency Alert Screen** (`/emergency`, `/emergency/:eventId`) — Active alert telemetry, risk level, live WebSocket updates, notification delivery status, contact acknowledgment, resolution/cancellation, and optional confirmed Manual SOS
8. **Trusted Contacts Management** (`/contacts`) — Create, edit, and remove up to 10 contacts with channel verification indicators
9. **Live Location Tracking** (`/location`) — Real-time Leaflet map, browser geolocation watch, backend sync, and emergency GPS sharing sessions
10. **Emergency History** (`/history`) — Filterable and paginated audit log of past emergencies
11. **Privacy & Consent Settings** (`/privacy`) — Granular consent toggles (`AUDIO_EVIDENCE`, `LIVE_LOCATION`, `EMERGENCY_NOTIFICATIONS`, `PRIVACY_ANALYTICS`) and 0–30 day retention sliders
12. **User Profile** (`/profile`) — Profile editor (`display_name`, `phone_number_e164`, `locale`, `timezone`) and account deletion workflow

## Backend Integration

This frontend is aligned with the backend API contract in `backend/docs/api-contract.md` on `main`:

- Base URL configured via `VITE_API_BASE_URL` (no trailing slash).
- Access tokens are kept strictly in memory; refresh tokens rotate automatically via `POST /api/v1/auth/refresh`.
- Passwords are **never** persisted to `localStorage` or `sessionStorage`.
- WebSocket channels (`/api/v1/ws/emergencies/{event_id}`, `/api/v1/ws/location/{session_id}`, `/api/v1/ws/notifications`) authenticate using single-use tickets from `POST /api/v1/auth/ws-ticket` via WebSocket subprotocols (`hushguard.v1`, `ticket.<secret>`).
- Email verification (`POST /api/v1/auth/verify-email` and `POST /api/v1/auth/resend-verification`) requires the signed-in account that requested the message. Verification tokens remain in the email and are preserved through sign-in redirects; the API does not return tokens. Resend requests report success only after email delivery is accepted.
- `GET /api/v1/location/current` returns an unwrapped location point when one exists and `{ "location": null }` when none exists.
- Notification WebSocket tickets derive their resource ID from the authenticated user; the client omits `resource_id` for the notifications scope. Emergency/location tickets continue to include their resource ID.
- Emergency requests may include `consent_record_id` when location is included; the backend validates that it is the caller's current LIVE_LOCATION consent.

## Local Setup & Execution

```bash
cd frontend
cp .env.example .env
# Edit .env and set VITE_API_BASE_URL (e.g. http://localhost:8000)

npm install
npm run dev
```

### Verification Commands

```bash
npm run lint
npm run build
npm test
```
