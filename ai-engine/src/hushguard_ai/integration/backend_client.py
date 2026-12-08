"""Backend FastAPI client for submitting AI-verified emergency detections."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Any

import httpx

from hushguard_ai.integration.schemas import (
    BackendDetectionPayload,
    BackendEmergencyCreatePayload,
    BackendLocationPayload,
    format_utc_z,
)
from hushguard_ai.risk.engine import RiskAssessment


def build_emergency_payload(
    assessment: RiskAssessment,
    subject_user_id: uuid.UUID | str,
    source_event_id: uuid.UUID | str | None = None,
    location: BackendLocationPayload | None = None,
) -> BackendEmergencyCreatePayload:
    """Convert a RiskAssessment into a strict backend EmergencyCreateIn JSON payload."""
    event_uuid = (
        uuid.UUID(str(source_event_id)) if source_event_id is not None else uuid.uuid4()
    )
    user_uuid = uuid.UUID(str(subject_user_id))
    ts_str = format_utc_z(assessment.timestamp)

    events = [e.strip()[:80] for e in assessment.detected_events if e.strip()][:20]
    if not events:
        events = [assessment.classification]

    detection = BackendDetectionPayload(
        timestamp=ts_str,
        classification=assessment.classification[:80],
        confidence=round(float(assessment.confidence), 4),
        risk_score=round(float(assessment.risk_score), 4),
        risk_level=assessment.risk_level.value,
        events=events,
        model_version=assessment.model_version[:64],
    )
    return BackendEmergencyCreatePayload(
        source="ai_engine",
        source_event_id=event_uuid,
        subject_user_id=user_uuid,
        occurred_at=ts_str,
        detection=detection,
        location=location,
    )


@dataclass(slots=True)
class BackendSubmissionResult:
    submitted: bool
    status_code: int | None
    idempotency_key: str
    payload: dict[str, Any]
    response_body: dict[str, Any] | None = None


class BackendEmergencyClient:
    """HTTP client that dispatches verified HIGH/CRITICAL alerts to /api/v1/emergencies."""

    def __init__(
        self,
        base_url: str,
        ai_engine_token: str,
        timeout_seconds: float = 10.0,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.ai_engine_token = ai_engine_token
        self._client = httpx.Client(
            base_url=self.base_url,
            timeout=timeout_seconds,
            transport=transport,
        )

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> "BackendEmergencyClient":
        return self

    def __exit__(self, *args: object) -> None:
        self.close()

    def submit_if_alert(
        self,
        assessment: RiskAssessment,
        subject_user_id: uuid.UUID | str,
        source_event_id: uuid.UUID | str | None = None,
        location: BackendLocationPayload | None = None,
        force: bool = False,
    ) -> BackendSubmissionResult:
        """Submit an emergency event to the backend when should_alert is True (or force=True)."""
        payload_model = build_emergency_payload(
            assessment=assessment,
            subject_user_id=subject_user_id,
            source_event_id=source_event_id,
            location=location,
        )
        payload_dict = payload_model.model_dump(mode="json", exclude_none=True)
        idem_key = f"ai-{payload_model.source_event_id}"

        if not assessment.should_alert and not force:
            return BackendSubmissionResult(
                submitted=False,
                status_code=None,
                idempotency_key=idem_key,
                payload=payload_dict,
                response_body=None,
            )

        resp = self._client.post(
            "/api/v1/emergencies",
            json=payload_dict,
            headers={
                "Authorization": f"Bearer {self.ai_engine_token}",
                "Idempotency-Key": idem_key,
            },
        )
        resp.raise_for_status()
        return BackendSubmissionResult(
            submitted=True,
            status_code=resp.status_code,
            idempotency_key=idem_key,
            payload=payload_dict,
            response_body=resp.json(),
        )
