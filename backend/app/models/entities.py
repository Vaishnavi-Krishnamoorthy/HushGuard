import uuid
from datetime import UTC, datetime

from sqlalchemy import Boolean, CheckConstraint, DateTime, ForeignKey, Index, Integer, JSON, String, Text, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base


def new_id() -> str:
    return str(uuid.uuid4())


def now_utc() -> datetime:
    return datetime.now(UTC)


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, onupdate=now_utc, server_default=func.now(), nullable=False)


class User(TimestampMixin, Base):
    __tablename__ = "users"
    __table_args__ = (CheckConstraint("role IN ('user','operator','admin')", name="ck_users_role"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    email: Mapped[str] = mapped_column(String(254), unique=True, index=True, nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    display_name: Mapped[str] = mapped_column(String(80), nullable=False)
    email_verified: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    role: Mapped[str] = mapped_column(String(20), default="user", nullable=False)
    disabled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    profile: Mapped["UserProfile"] = relationship(back_populates="user", cascade="all, delete-orphan", uselist=False)
    contacts: Mapped[list["TrustedContact"]] = relationship(back_populates="owner", cascade="all, delete-orphan")
    emergencies: Mapped[list["EmergencyEvent"]] = relationship(back_populates="owner", cascade="all, delete-orphan")
    locations: Mapped[list["GPSLocation"]] = relationship(back_populates="owner", cascade="all, delete-orphan")
    privacy_setting: Mapped["PrivacySetting"] = relationship(back_populates="user", cascade="all, delete-orphan", uselist=False)


class UserProfile(TimestampMixin, Base):
    __tablename__ = "user_profiles"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), unique=True, nullable=False)
    phone_number_e164: Mapped[str | None] = mapped_column(String(16))
    locale: Mapped[str] = mapped_column(String(16), default="en", nullable=False)
    timezone: Mapped[str] = mapped_column(String(64), default="UTC", nullable=False)
    user: Mapped[User] = relationship(back_populates="profile")


class TrustedContact(TimestampMixin, Base):
    __tablename__ = "trusted_contacts"
    __table_args__ = (
        UniqueConstraint("owner_id", "phone_number_e164", name="uq_contact_owner_phone"),
        UniqueConstraint("owner_id", "email", name="uq_contact_owner_email"),
        Index("ix_contacts_owner_created", "owner_id", "created_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    owner_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    display_name: Mapped[str] = mapped_column(String(80), nullable=False)
    phone_number_e164: Mapped[str | None] = mapped_column(String(16))
    email: Mapped[str | None] = mapped_column(String(254))
    relationship_label: Mapped[str | None] = mapped_column("relationship", String(40))
    notification_channels: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    verified_channels: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    auth_version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    owner: Mapped[User] = relationship(back_populates="contacts")


class EmergencyEvent(TimestampMixin, Base):
    __tablename__ = "emergency_events"
    __table_args__ = (
        UniqueConstraint("owner_id", "source", "source_event_id", name="uq_emergency_source_event"),
        UniqueConstraint("owner_id", "idempotency_key", name="uq_emergency_idempotency"),
        CheckConstraint("source IN ('mobile_app','ai_engine')", name="ck_emergency_source"),
        CheckConstraint("status IN ('OPEN','ACKNOWLEDGED','RESOLVED','CANCELLED')", name="ck_emergency_status"),
        CheckConstraint("risk_level IN ('NORMAL','LOW','ELEVATED','HIGH','CRITICAL')", name="ck_emergency_risk"),
        CheckConstraint("confidence >= 0 AND confidence <= 1", name="ck_emergency_confidence"),
        CheckConstraint("risk_score >= 0 AND risk_score <= 1", name="ck_emergency_risk_score"),
        Index("ix_emergency_owner_created", "owner_id", "created_at"),
        Index("ix_emergency_status_created", "status", "created_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    owner_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    source: Mapped[str] = mapped_column(String(20), nullable=False)
    source_event_id: Mapped[str] = mapped_column(String(36), nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(128), nullable=False)
    request_fingerprint: Mapped[str] = mapped_column(String(64), nullable=False)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    detection_timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    classification: Mapped[str] = mapped_column(String(80), nullable=False)
    confidence: Mapped[float] = mapped_column(nullable=False)
    risk_score: Mapped[float] = mapped_column(nullable=False)
    risk_level: Mapped[str] = mapped_column(String(12), nullable=False)
    detection_events: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    model_version: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="OPEN", nullable=False)
    status_reason: Mapped[str | None] = mapped_column(String(240))
    acknowledged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    owner: Mapped[User] = relationship(back_populates="emergencies")
    locations: Mapped[list["GPSLocation"]] = relationship(back_populates="event", cascade="all, delete-orphan")
    sessions: Mapped[list["LocationSharingSession"]] = relationship(back_populates="event", cascade="all, delete-orphan")
    evidence: Mapped[list["AudioEvidence"]] = relationship(back_populates="event", cascade="all, delete-orphan")


class LocationSharingSession(TimestampMixin, Base):
    __tablename__ = "location_sharing_sessions"
    __table_args__ = (Index("ix_location_sessions_event_status", "event_id", "status"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    owner_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    event_id: Mapped[str] = mapped_column(ForeignKey("emergency_events.id", ondelete="CASCADE"), nullable=False)
    status: Mapped[str] = mapped_column(String(12), default="ACTIVE", nullable=False)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    stopped_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    event: Mapped[EmergencyEvent] = relationship(back_populates="sessions")
    allowed_contacts: Mapped[list["LocationSessionContact"]] = relationship(back_populates="session", cascade="all, delete-orphan")


class LocationSessionContact(Base):
    __tablename__ = "location_session_contacts"
    __table_args__ = (UniqueConstraint("session_id", "contact_id", name="uq_location_session_contact"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    session_id: Mapped[str] = mapped_column(ForeignKey("location_sharing_sessions.id", ondelete="CASCADE"), nullable=False)
    contact_id: Mapped[str] = mapped_column(ForeignKey("trusted_contacts.id", ondelete="CASCADE"), nullable=False)
    session: Mapped[LocationSharingSession] = relationship(back_populates="allowed_contacts")
    contact: Mapped[TrustedContact] = relationship()


class GPSLocation(TimestampMixin, Base):
    __tablename__ = "gps_locations"
    __table_args__ = (
        CheckConstraint("latitude >= -90 AND latitude <= 90", name="ck_location_latitude"),
        CheckConstraint("longitude >= -180 AND longitude <= 180", name="ck_location_longitude"),
        CheckConstraint("accuracy_m >= 0 AND accuracy_m <= 10000", name="ck_location_accuracy"),
        Index("ix_locations_owner_recorded", "owner_id", "recorded_at"),
        Index("ix_locations_event_recorded", "event_id", "recorded_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    owner_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    event_id: Mapped[str | None] = mapped_column(ForeignKey("emergency_events.id", ondelete="CASCADE"))
    sharing_session_id: Mapped[str | None] = mapped_column(ForeignKey("location_sharing_sessions.id", ondelete="SET NULL"))
    latitude: Mapped[float] = mapped_column(nullable=False)
    longitude: Mapped[float] = mapped_column(nullable=False)
    accuracy_m: Mapped[float] = mapped_column(nullable=False)
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    owner: Mapped[User] = relationship(back_populates="locations")
    event: Mapped[EmergencyEvent | None] = relationship(back_populates="locations")


class AudioEvidence(TimestampMixin, Base):
    __tablename__ = "audio_evidence"
    __table_args__ = (
        CheckConstraint("size_bytes > 0 AND size_bytes <= 15728640", name="ck_evidence_size"),
        CheckConstraint("duration_seconds >= 1 AND duration_seconds <= 30", name="ck_evidence_duration"),
        Index("ix_evidence_owner_expires", "owner_id", "expires_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    owner_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    event_id: Mapped[str] = mapped_column(ForeignKey("emergency_events.id", ondelete="CASCADE"), nullable=False)
    consent_record_id: Mapped[str] = mapped_column(ForeignKey("consent_records.id", ondelete="CASCADE"), nullable=False)
    storage_key: Mapped[str] = mapped_column(String(255), unique=True, nullable=False)
    content_type: Mapped[str] = mapped_column(String(80), nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    duration_seconds: Mapped[float] = mapped_column(nullable=False)
    captured_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    event: Mapped[EmergencyEvent] = relationship(back_populates="evidence")


class DeviceRegistration(TimestampMixin, Base):
    __tablename__ = "device_registrations"
    __table_args__ = (
        UniqueConstraint("user_id", "device_id", name="uq_device_user_device"),
        CheckConstraint("platform IN ('ios','android','web')", name="ck_device_platform"),
        Index("ix_devices_user_active", "user_id", "active"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    platform: Mapped[str] = mapped_column(String(12), nullable=False)
    device_id: Mapped[str] = mapped_column(String(36), nullable=False)
    token_ciphertext: Mapped[str] = mapped_column(Text, nullable=False)
    active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class Notification(TimestampMixin, Base):
    __tablename__ = "notifications"
    __table_args__ = (
        CheckConstraint("channel IN ('sms','email','push')", name="ck_notification_channel"),
        CheckConstraint("status IN ('QUEUED','SENT','DELIVERED','FAILED','DISABLED')", name="ck_notification_status"),
        Index("ix_notifications_owner_created", "owner_id", "created_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    owner_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    event_id: Mapped[str | None] = mapped_column(ForeignKey("emergency_events.id", ondelete="SET NULL"))
    contact_id: Mapped[str | None] = mapped_column(ForeignKey("trusted_contacts.id", ondelete="SET NULL"))
    device_registration_id: Mapped[str | None] = mapped_column(ForeignKey("device_registrations.id", ondelete="SET NULL"))
    channel: Mapped[str] = mapped_column(String(12), nullable=False)
    status: Mapped[str] = mapped_column(String(12), nullable=False)
    title: Mapped[str] = mapped_column(String(120), nullable=False)
    body: Mapped[str] = mapped_column(String(1000), nullable=False)
    recipient_address: Mapped[str | None] = mapped_column(String(254))
    attempts: Mapped[list["NotificationDeliveryAttempt"]] = relationship(back_populates="notification", cascade="all, delete-orphan")


class NotificationDeliveryAttempt(Base):
    __tablename__ = "notification_delivery_attempts"
    __table_args__ = (
        CheckConstraint("status IN ('SENT','DELIVERED','FAILED','DISABLED')", name="ck_delivery_status"),
        Index("ix_delivery_notification_attempted", "notification_id", "attempted_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    notification_id: Mapped[str] = mapped_column(ForeignKey("notifications.id", ondelete="CASCADE"), nullable=False)
    provider: Mapped[str] = mapped_column(String(24), nullable=False)
    status: Mapped[str] = mapped_column(String(12), nullable=False)
    provider_message_id: Mapped[str | None] = mapped_column(String(128))
    error_code: Mapped[str | None] = mapped_column(String(80))
    attempted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, nullable=False)
    notification: Mapped[Notification] = relationship(back_populates="attempts")


class ConsentRecord(Base):
    __tablename__ = "consent_records"
    __table_args__ = (
        CheckConstraint("consent_type IN ('AUDIO_EVIDENCE','LIVE_LOCATION','EMERGENCY_NOTIFICATIONS','PRIVACY_ANALYTICS')", name="ck_consent_type"),
        CheckConstraint("source IN ('mobile_app','web')", name="ck_consent_source"),
        Index("ix_consent_owner_type_recorded", "user_id", "consent_type", "recorded_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    consent_type: Mapped[str] = mapped_column(String(32), nullable=False)
    granted: Mapped[bool] = mapped_column(Boolean, nullable=False)
    policy_version: Mapped[str] = mapped_column(String(32), nullable=False)
    source: Mapped[str] = mapped_column(String(16), nullable=False)
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, nullable=False)


class PrivacySetting(TimestampMixin, Base):
    __tablename__ = "privacy_settings"
    __table_args__ = (
        CheckConstraint("audio_retention_days >= 0 AND audio_retention_days <= 30", name="ck_privacy_audio_retention"),
        CheckConstraint("location_history_retention_days >= 0 AND location_history_retention_days <= 30", name="ck_privacy_location_retention"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), unique=True, nullable=False)
    audio_retention_days: Mapped[int] = mapped_column(Integer, default=7, nullable=False)
    location_history_retention_days: Mapped[int] = mapped_column(Integer, default=7, nullable=False)
    user: Mapped[User] = relationship(back_populates="privacy_setting")


class AuditLog(Base):
    __tablename__ = "audit_logs"
    __table_args__ = (Index("ix_audit_actor_created", "actor_user_id", "created_at"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    actor_user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    action: Mapped[str] = mapped_column(String(80), nullable=False)
    resource_type: Mapped[str] = mapped_column(String(40), nullable=False)
    resource_id: Mapped[str | None] = mapped_column(String(36))
    ip_address: Mapped[str | None] = mapped_column(String(45))
    details: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, nullable=False)


class RefreshToken(Base):
    __tablename__ = "refresh_tokens"
    __table_args__ = (Index("ix_refresh_user_revoked", "user_id", "revoked_at"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    family_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, nullable=False)


class EmailVerificationToken(Base):
    __tablename__ = "email_verification_tokens"
    __table_args__ = (UniqueConstraint("user_id", name="uq_email_verification_user"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    consumed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, nullable=False)


class WebSocketTicket(Base):
    __tablename__ = "websocket_tickets"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    contact_id: Mapped[str | None] = mapped_column(ForeignKey("trusted_contacts.id", ondelete="CASCADE"))
    contact_auth_version: Mapped[int | None] = mapped_column(Integer)
    scope: Mapped[str] = mapped_column(String(20), nullable=False)
    resource_id: Mapped[str] = mapped_column(String(36), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    consumed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ContactVerificationChallenge(Base):
    __tablename__ = "contact_verification_challenges"
    __table_args__ = (Index("ix_contact_challenge_contact_expires", "contact_id", "expires_at"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    contact_id: Mapped[str] = mapped_column(ForeignKey("trusted_contacts.id", ondelete="CASCADE"), nullable=False)
    channel: Mapped[str] = mapped_column(String(12), nullable=False)
    code_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    consumed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, nullable=False)


class AccountDeletionRequest(Base):
    __tablename__ = "account_deletion_requests"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    requested_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, nullable=False)
    purge_after: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
