# HushGuard AI Engine – Backend Integration Guide

This document describes how the `ai-engine/` service integrates with the HushGuard FastAPI backend (`backend/docs/api-contract.md`) without modifying backend source code.

## 1. AI Engine Structured Assessment Output

Every window evaluated by `HushGuardAIService` / `AcousticAnalysisResponse` returns:

```json
{
  "classification": "screaming",
  "confidence": 0.91,
  "risk_score": 0.872,
  "risk_level": "CRITICAL",
  "detected_events": ["screaming", "glass_breaking"],
  "timestamp": "2026-12-06T10:30:00Z",
  "model_version": "1.0.0",
  "secondary_assessment_required": false,
  "should_alert": true,
  "pipeline_stage": "ALERT",
  "reasons": [
    "DETECT: Primary class 'screaming' (confidence=0.91, raw_dBFS=-18.4, vad_active=true).",
    "VERIFY: Distress-relevant class 'screaming' passed confidence threshold (0.91).",
    "ASSESS: Temporal persistence across 2 verified distress windows (+0.19).",
    "ASSESS: High-risk combination 'glass_breaking' + vocal distress (+0.25).",
    "ALERT: Emergency threshold met (CRITICAL, score=0.87); dispatching backend alert."
  ]
}
```

### Field Mapping

| Field | Type | Description |
| :--- | :--- | :--- |
| `classification` | `string` | Primary predicted acoustic class (1–80 chars). |
| `confidence` | `float` | Softmax probability of primary class (`0.0..1.0`). |
| `risk_score` | `float` | Continuous risk score (`0.0..1.0`) after temporal, combination, noise, and hysteresis adjustments. |
| `risk_level` | `enum` | `NORMAL`, `LOW`, `ELEVATED`, `HIGH`, or `CRITICAL`. |
| `detected_events` | `list[string]` | Ordered unique active/recent events within the temporal horizon (1–20 items). |
| `timestamp` | `string` | RFC 3339 UTC timestamp ending in `Z`. |
| `model_version` | `string` | Semantic version of the deployed model (`1.0.0`). |
| `secondary_assessment_required` | `bool` | `true` when an isolated event or `ELEVATED` state awaits temporal verification before alerting. |
| `should_alert` | `bool` | `true` only when `risk_level` is `HIGH` or `CRITICAL` and confirmed by multiple acoustic episodes, each separated by observed quiet cessation and distress evidence starting at or after the quiet interval ends. |
| `pipeline_stage` | `enum` | Current stage reached: `DETECT`, `VERIFY`, `ASSESS`, or `ALERT`. |
| `reasons` | `list[string]` | Human-interpretable rationale for every decision step. |

## 2. FastAPI Backend Ingestion Contract (`POST /api/v1/emergencies`)

Per `backend/docs/api-contract.md` and `backend/app/schemas.py` (`EmergencyCreateIn` and `DetectionIn` with `extra="forbid"`), `BackendEmergencyClient` only dispatches alerts when `should_alert` is `True` (unless `force=True` is explicitly passed).

### Request Headers

- `Authorization: Bearer <AI_ENGINE_TOKEN>` (configured backend service credential with `detection:write` scope)
- `Idempotency-Key: ai-<source_event_id>` (1–128 safe ASCII characters `[A-Za-z0-9._:-]`)
- `Content-Type: application/json`

### Request Body

```json
{
  "source": "ai_engine",
  "source_event_id": "550e8400-e29b-41d4-a716-446655440000",
  "subject_user_id": "660e8400-e29b-41d4-a716-446655440001",
  "occurred_at": "2026-12-06T10:30:00Z",
  "detection": {
    "timestamp": "2026-12-06T10:30:00Z",
    "classification": "screaming",
    "confidence": 0.91,
    "risk_score": 0.872,
    "risk_level": "CRITICAL",
    "events": ["screaming", "glass_breaking"],
    "model_version": "1.0.0"
  }
}
```

### Contract Guarantees Enforced by `BackendEmergencyClient`

1. **Strict schema isolation:** `BackendDetectionPayload` sends only the 7 fields permitted by `backend/app/schemas.py::DetectionIn` (`timestamp`, `classification`, `confidence`, `risk_score`, `risk_level`, `events`, `model_version`) because backend `StrictModel` rejects unknown properties (`422 VALIDATION_ERROR`).
2. **Timestamp compliance:** Timestamps are formatted in UTC with `Z` suffix (`format_utc_z`), staying within the backend's `[-24h, +10m]` acceptance window.
3. **Idempotent alert delivery:** Each alert event generates a deterministic `source_event_id` UUID and matching `Idempotency-Key` so network retries safely return `200` instead of creating duplicate emergencies.
4. **Optional location privacy:** `location` (`CoordinateIn`) is omitted unless explicitly supplied by the host client with user `LIVE_LOCATION` consent.

## 3. Standalone AI Microservice Endpoints

When running `hushguard_ai.integration.api:create_app`:

- Every route requires `Authorization: Bearer <owner-token>`, including `GET /health`. Tokens are configured in `HUSHGUARD_AI_API_TOKENS` as a JSON object mapping authenticated owner IDs to distinct random secrets. The API derives ownership from the credential and scopes session IDs to that owner. See `docs/security.md` for deployment and rotation guidance.
- `GET /health` — Returns service readiness, active inference backend (`onnx` or `pytorch`), and `model_version` after authentication.
- `POST /v1/analyze/waveform` — Analyzes a JSON float waveform (`samples`, `sample_rate`, `session_id`) and updates the session's risk state.
- `POST /v1/analyze/audio-file` — Analyzes a WAV/FLAC audio file via multipart form-data after checking upload bytes and decoded metadata.
- `POST /v1/stream/chunk` — Pushes a bounded audio chunk into the session's sliding-window buffer and returns a list of `AcousticAnalysisResponse` objects for every completed 2.0s window (0.5s hop). Overlapping and adjacent distress windows remain one acoustic episode. A new confirmation requires a near-silent, no-VAD cessation window followed by distress evidence beginning at or after that interval ends.
- `POST /v1/stream/reset?session_id=...` — Clears stream buffer and risk hysteresis state for a session.

The service rejects request bodies over 12 MiB, waveform requests longer than 5 seconds, and audio uploads over 10 MiB or 10 decoded seconds. Waveform samples must be finite and within `[-1, 1]`; supported sample rates are 8–96 kHz. A supplied timestamp is only accepted within 30 seconds of server time and is not used as the evaluation time. Sessions are owner-scoped, limited to 128 active sessions per process, and expire after 30 idle minutes. Requests for another owner's session return `404` without changing that owner's state.

These limits and acoustic-episode checks reduce abuse and duplicated evidence. The model remains experimental: its reported held-out accuracy is 60.41%, and it is not validated as emergency-grade or guaranteed to detect events. Preserve the model limitations and dataset rights disclosures in `docs/model-performance.md` and `docs/dataset-documentation.md`.
