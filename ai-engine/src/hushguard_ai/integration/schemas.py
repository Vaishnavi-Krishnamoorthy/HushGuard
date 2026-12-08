"""Pydantic schemas compatible with HushGuard AI service and FastAPI backend API contract."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from hushguard_ai.risk.engine import RiskAssessment


def format_utc_z(dt: datetime) -> str:
    """Format a timezone-aware datetime as RFC 3339 UTC ending in Z."""
    utc_dt = dt.astimezone(timezone.utc) if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    return utc_dt.isoformat().replace("+00:00", "Z")


class AcousticAnalysisResponse(BaseModel):
    """Structured JSON returned by the AI Acoustic Distress Detection Engine."""

    model_config = ConfigDict(extra="forbid")

    classification: str = Field(min_length=1, max_length=80)
    confidence: float = Field(ge=0.0, le=1.0)
    risk_score: float = Field(ge=0.0, le=1.0)
    risk_level: Literal["NORMAL", "LOW", "ELEVATED", "HIGH", "CRITICAL"]
    detected_events: list[str] = Field(min_length=1, max_length=20)
    timestamp: str
    model_version: str = Field(min_length=1, max_length=64)
    secondary_assessment_required: bool
    should_alert: bool
    pipeline_stage: Literal["DETECT", "VERIFY", "ASSESS", "ALERT"]
    reasons: list[str] = Field(default_factory=list)

    @classmethod
    def from_assessment(cls, assessment: RiskAssessment) -> "AcousticAnalysisResponse":
        return cls(
            classification=assessment.classification,
            confidence=assessment.confidence,
            risk_score=assessment.risk_score,
            risk_level=assessment.risk_level.value,
            detected_events=assessment.detected_events[:20],
            timestamp=format_utc_z(assessment.timestamp),
            model_version=assessment.model_version,
            secondary_assessment_required=assessment.secondary_assessment_required,
            should_alert=assessment.should_alert,
            pipeline_stage=assessment.pipeline_stage,  # type: ignore[arg-type]
            reasons=assessment.reasons,
        )


class BackendDetectionPayload(BaseModel):
    """Exact match for backend/app/schemas.py DetectionIn (extra='forbid')."""

    model_config = ConfigDict(extra="forbid")

    timestamp: str
    classification: str = Field(min_length=1, max_length=80)
    confidence: float = Field(ge=0.0, le=1.0)
    risk_score: float = Field(ge=0.0, le=1.0)
    risk_level: Literal["NORMAL", "LOW", "ELEVATED", "HIGH", "CRITICAL"]
    events: list[str] = Field(min_length=1, max_length=20)
    model_version: str = Field(min_length=1, max_length=64)


class BackendLocationPayload(BaseModel):
    """Exact match for backend/app/schemas.py CoordinateIn."""

    model_config = ConfigDict(extra="forbid")

    latitude: float = Field(ge=-90.0, le=90.0)
    longitude: float = Field(ge=-180.0, le=180.0)
    accuracy_m: float = Field(ge=0.0, le=10000.0)
    recorded_at: str


class BackendEmergencyCreatePayload(BaseModel):
    """Exact match for backend/app/schemas.py EmergencyCreateIn (extra='forbid')."""

    model_config = ConfigDict(extra="forbid")

    source: Literal["ai_engine"] = "ai_engine"
    source_event_id: UUID
    subject_user_id: UUID
    occurred_at: str
    detection: BackendDetectionPayload
    location: BackendLocationPayload | None = None
