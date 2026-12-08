from datetime import timedelta

from app.core.config import settings
from app.core.time import iso_utc, utc_now
from app.models import (
    AudioEvidence,
    ConsentRecord,
    EmergencyEvent,
    GPSLocation,
    Notification,
    NotificationDeliveryAttempt,
    PrivacySetting,
    TrustedContact,
    User,
    UserProfile,
)
from sqlalchemy.orm import Session


def user_json(user: User) -> dict:
    return {
        "id": user.id,
        "email": user.email,
        "email_verified": user.email_verified,
        "display_name": user.display_name,
        "created_at": iso_utc(user.created_at),
    }


def profile_json(user: User, profile: UserProfile | None) -> dict:
    return {
        "display_name": user.display_name,
        "phone_number_e164": profile.phone_number_e164 if profile else None,
        "locale": profile.locale if profile else "en",
        "timezone": profile.timezone if profile else "UTC",
        "updated_at": iso_utc(profile.updated_at if profile else user.updated_at),
    }


def contact_json(contact: TrustedContact) -> dict:
    return {
        "id": contact.id,
        "display_name": contact.display_name,
        "phone_number_e164": contact.phone_number_e164,
        "email": contact.email,
        "relationship": contact.relationship_label,
        "notification_channels": contact.notification_channels or [],
        "verified_channels": contact.verified_channels or [],
        "created_at": iso_utc(contact.created_at),
    }


def location_json(location: GPSLocation, include_maps: bool = True) -> dict:
    result = {
        "id": location.id,
        "latitude": location.latitude,
        "longitude": location.longitude,
        "accuracy_m": location.accuracy_m,
        "recorded_at": iso_utc(location.recorded_at),
    }
    if include_maps:
        result["maps_url"] = f"https://www.google.com/maps?q={location.latitude},{location.longitude}"
    return result


def emergency_json(db: Session, event: EmergencyEvent, contact_view: bool = False) -> dict:
    detection = {
        "timestamp": iso_utc(event.detection_timestamp),
        "classification": event.classification,
        "risk_level": event.risk_level,
        "events": event.detection_events,
    }
    if contact_view:
        return {
            "id": event.id,
            "occurred_at": iso_utc(event.occurred_at),
            "status": event.status,
            "detection": detection,
            "created_at": iso_utc(event.created_at),
        }

    detection.update({"confidence": event.confidence, "risk_score": event.risk_score, "model_version": event.model_version})
    privacy = db.query(PrivacySetting).filter(PrivacySetting.user_id == event.owner_id).first()
    retention_days = privacy.location_history_retention_days if privacy else settings.location_retention_days_default
    location = None
    if retention_days > 0:
        location = (
            db.query(GPSLocation)
            .filter(
                GPSLocation.event_id == event.id,
                GPSLocation.recorded_at >= utc_now() - timedelta(days=retention_days),
            )
            .order_by(GPSLocation.recorded_at.desc())
            .first()
        )
    summary = {"queued": 0, "disabled": 0, "failed": 0}
    for row in db.query(Notification).filter(Notification.event_id == event.id).all():
        if row.status == "QUEUED" or row.status == "SENT" or row.status == "DELIVERED":
            summary["queued"] += 1
        elif row.status == "FAILED":
            summary["failed"] += 1
        elif row.status == "DISABLED":
            summary["disabled"] += 1
    return {
        "id": event.id,
        "owner_id": event.owner_id,
        "source": event.source,
        "source_event_id": event.source_event_id,
        "occurred_at": iso_utc(event.occurred_at),
        "status": event.status,
        "detection": detection,
        "location": location_json(location) if location else None,
        "created_at": iso_utc(event.created_at),
        "notification_summary": summary,
    }


def evidence_json(evidence: AudioEvidence) -> dict:
    return {
        "id": evidence.id,
        "event_id": evidence.event_id,
        "content_type": evidence.content_type,
        "size_bytes": evidence.size_bytes,
        "duration_seconds": evidence.duration_seconds,
        "captured_at": iso_utc(evidence.captured_at),
        "expires_at": iso_utc(evidence.expires_at),
        "encrypted": True,
        "created_at": iso_utc(evidence.created_at),
    }


def consent_json(record: ConsentRecord) -> dict:
    return {
        "id": record.id,
        "consent_type": record.consent_type,
        "granted": record.granted,
        "policy_version": record.policy_version,
        "source": record.source,
        "recorded_at": iso_utc(record.recorded_at),
        "revoked_at": None if record.granted else iso_utc(record.recorded_at),
    }


def privacy_json(setting: PrivacySetting) -> dict:
    return {
        "audio_retention_days": setting.audio_retention_days,
        "location_history_retention_days": setting.location_history_retention_days,
        "updated_at": iso_utc(setting.updated_at),
    }


def notification_json(notification: Notification, db: Session | None = None) -> dict:
    result = {
        "id": notification.id,
        "event_id": notification.event_id,
        "channel": notification.channel,
        "status": notification.status,
        "created_at": iso_utc(notification.created_at),
        "updated_at": iso_utc(notification.updated_at),
    }
    if db is not None:
        attempts = (
            db.query(NotificationDeliveryAttempt)
            .filter(NotificationDeliveryAttempt.notification_id == notification.id)
            .order_by(NotificationDeliveryAttempt.attempted_at.asc())
            .all()
        )
        result["attempts"] = [
            {
                "attempted_at": iso_utc(item.attempted_at),
                "status": item.status,
                "provider": item.provider,
                "provider_message_id": item.provider_message_id,
                "error_code": item.error_code,
            }
            for item in attempts
        ]
    return result
