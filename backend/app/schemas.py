from datetime import datetime
import re
from typing import Literal
from uuid import UUID

from pydantic import AnyHttpUrl, BaseModel, ConfigDict, EmailStr, Field, field_validator, model_validator


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class RegisterIn(StrictModel):
    email: EmailStr
    password: str = Field(min_length=12, max_length=128)
    display_name: str = Field(min_length=1, max_length=80)


class LoginIn(StrictModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class RefreshIn(StrictModel):
    refresh_token: str = Field(min_length=20, max_length=256)


class LogoutIn(RefreshIn):
    pass


class EmailVerificationIn(StrictModel):
    token: str = Field(min_length=32, max_length=256)


class EmailVerificationOut(StrictModel):
    verified: bool
    message: str = Field(min_length=1, max_length=120)


class VerificationEmailSentOut(StrictModel):
    status: Literal["sent"]
    message: str = Field(min_length=1, max_length=120)


class DeleteAccountIn(StrictModel):
    password: str = Field(min_length=1, max_length=128)
    confirmation: Literal["DELETE"]


class ProfileUpdateIn(StrictModel):
    display_name: str | None = Field(default=None, min_length=1, max_length=80)
    phone_number_e164: str | None = Field(default=None, max_length=16)
    locale: str | None = Field(default=None, min_length=2, max_length=16)
    timezone: str | None = Field(default=None, min_length=1, max_length=64)

    @model_validator(mode="after")
    def has_updates(self):
        if not self.model_fields_set:
            raise ValueError("At least one profile field is required.")
        if self.phone_number_e164 is not None and self.phone_number_e164 and not re.fullmatch(r"\+[1-9][0-9]{7,14}", self.phone_number_e164):
            raise ValueError("Phone number must use E.164 format.")
        return self


class ContactIn(StrictModel):
    display_name: str = Field(min_length=1, max_length=80)
    phone_number_e164: str | None = Field(default=None, max_length=16)
    email: EmailStr | None = None
    relationship: str | None = Field(default=None, max_length=40)
    notification_channels: list[Literal["sms", "email", "push"]] = Field(default_factory=list, max_length=3)

    @model_validator(mode="after")
    def contact_method_required(self):
        if not self.phone_number_e164 and not self.email:
            raise ValueError("At least one of phone_number_e164 or email is required.")
        if self.phone_number_e164 and not re.fullmatch(r"\+[1-9][0-9]{7,14}", self.phone_number_e164):
            raise ValueError("Phone number must use E.164 format.")
        if "sms" in self.notification_channels and not self.phone_number_e164:
            raise ValueError("sms channel requires phone_number_e164.")
        if "email" in self.notification_channels and not self.email:
            raise ValueError("email channel requires email.")
        if len(set(self.notification_channels)) != len(self.notification_channels):
            raise ValueError("notification_channels must not contain duplicates.")
        return self


class DetectionIn(StrictModel):
    timestamp: datetime
    classification: str = Field(min_length=1, max_length=80)
    confidence: float = Field(ge=0, le=1)
    risk_score: float = Field(ge=0, le=1)
    risk_level: Literal["NORMAL", "LOW", "ELEVATED", "HIGH", "CRITICAL"]
    events: list[str] = Field(min_length=1, max_length=20)
    model_version: str = Field(min_length=1, max_length=64)

    @field_validator("timestamp")
    @classmethod
    def timestamp_requires_timezone(cls, value: datetime):
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("timestamp must include a UTC offset.")
        return value

    @field_validator("events")
    @classmethod
    def event_labels_are_bounded(cls, value: list[str]):
        if any(not label.strip() or len(label) > 80 for label in value):
            raise ValueError("Each event label must contain 1–80 characters.")
        return value


class CoordinateIn(StrictModel):
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)
    accuracy_m: float = Field(ge=0, le=10000)
    recorded_at: datetime

    @field_validator("recorded_at")
    @classmethod
    def timestamp_requires_timezone(cls, value: datetime):
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("recorded_at must include a UTC offset.")
        return value


class EmergencyCreateIn(StrictModel):
    source: Literal["mobile_app", "ai_engine"]
    source_event_id: UUID
    subject_user_id: UUID | None = None
    occurred_at: datetime
    detection: DetectionIn
    location: CoordinateIn | None = None
    consent_record_id: UUID | None = None

    @model_validator(mode="after")
    def consent_record_requires_location(self):
        if self.consent_record_id is not None and self.location is None:
            raise ValueError("consent_record_id may only be provided with location.")
        return self

    @field_validator("occurred_at")
    @classmethod
    def timestamp_requires_timezone(cls, value: datetime):
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("occurred_at must include a UTC offset.")
        return value


class EmergencyStatusIn(StrictModel):
    status: Literal["CANCELLED"]
    reason: str = Field(min_length=1, max_length=240)


class AcknowledgeIn(StrictModel):
    message: str | None = Field(default=None, max_length=240)


class ResolveIn(StrictModel):
    resolution: Literal["RESOLVED", "CANCELLED"]
    reason: str = Field(min_length=1, max_length=240)


class LocationIn(CoordinateIn):
    event_id: UUID | None = None
    sharing_session_id: UUID | None = None


class LocationShareStartIn(StrictModel):
    event_id: UUID
    contact_ids: list[UUID] = Field(min_length=1, max_length=10)
    expires_in_seconds: int = Field(ge=60, le=86400)

    @field_validator("contact_ids")
    @classmethod
    def unique_contact_ids(cls, value: list[UUID]):
        if len(value) != len(set(value)):
            raise ValueError("contact_ids must be unique.")
        return value


class LocationShareStopIn(StrictModel):
    session_id: UUID


class DeviceRegistrationIn(StrictModel):
    platform: Literal["ios", "android", "web"]
    device_token: str = Field(min_length=1, max_length=4096)
    device_id: UUID


class NotificationTestIn(StrictModel):
    device_registration_id: UUID


class PrivacySettingsIn(StrictModel):
    audio_retention_days: int = Field(ge=0, le=30)
    location_history_retention_days: int = Field(ge=0, le=30)


class ConsentIn(StrictModel):
    consent_type: Literal["AUDIO_EVIDENCE", "LIVE_LOCATION", "EMERGENCY_NOTIFICATIONS", "PRIVACY_ANALYTICS"]
    granted: bool
    policy_version: str = Field(min_length=1, max_length=32)
    source: Literal["mobile_app", "web"]


class WebSocketTicketIn(StrictModel):
    scope: Literal["emergency", "location", "notifications"]
    resource_id: UUID | None = None

    @model_validator(mode="after")
    def require_scoped_resource(self):
        if self.scope in {"emergency", "location"} and self.resource_id is None:
            raise ValueError("resource_id is required for emergency and location scopes.")
        return self


class LocationPointOut(StrictModel):
    id: UUID
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)
    accuracy_m: float = Field(ge=0, le=10000)
    recorded_at: datetime
    maps_url: AnyHttpUrl

    @field_validator("recorded_at")
    @classmethod
    def response_timestamp_requires_timezone(cls, value: datetime):
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("recorded_at must include a UTC offset.")
        return value


class LocationCurrentMissingOut(StrictModel):
    location: None = None


class VerificationChallengeIn(StrictModel):
    channel: Literal["sms", "email"]


class ContactVerifyIn(StrictModel):
    channel: Literal["sms", "email"]
    code: str = Field(min_length=6, max_length=6, pattern=r"^[0-9]{6}$")
