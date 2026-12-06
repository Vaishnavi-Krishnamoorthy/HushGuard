import asyncio
from datetime import UTC, datetime

from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.db import SessionLocal
from app.core.security import create_contact_action_token
from app.core.time import iso_utc
from app.integrations.providers import deliver, provider_configured
from app.models import (
    ConsentRecord,
    DeviceRegistration,
    EmergencyEvent,
    GPSLocation,
    LocationSessionContact,
    LocationSharingSession,
    Notification,
    NotificationDeliveryAttempt,
    TrustedContact,
    User,
)
from app.websocket.manager import manager


def latest_consent(db: Session, user_id: str, consent_type: str) -> ConsentRecord | None:
    return (
        db.query(ConsentRecord)
        .filter(ConsentRecord.user_id == user_id, ConsentRecord.consent_type == consent_type)
        .order_by(ConsentRecord.recorded_at.desc())
        .first()
    )


def queue_emergency_notifications(db: Session, owner: User, event: EmergencyEvent, location: dict | None) -> dict[str, int]:
    totals = {"queued": 0, "disabled": 0, "failed": 0}
    if event.risk_level not in settings.notification_risk_levels:
        return totals
    consent = latest_consent(db, owner.id, "EMERGENCY_NOTIFICATIONS")
    if consent is None or not consent.granted:
        return totals

    map_link = (
        f" Location: https://www.google.com/maps?q={location['latitude']},{location['longitude']}"
        if location
        else ""
    )
    contacts = (
        db.query(TrustedContact)
        .filter(TrustedContact.owner_id == owner.id)
        .all()
    )
    for contact in contacts:
        content = f"HushGuard emergency alert ({event.risk_level}). Event reference: {event.id}.{map_link}"
        for channel in contact.notification_channels or []:
            address = contact.phone_number_e164 if channel == "sms" else contact.email if channel == "email" else None
            verified = channel in (contact.verified_channels or [])
            configured = provider_configured(channel)
            status_value = "QUEUED" if channel != "push" and verified and configured and address else "DISABLED"
            notification = Notification(
                owner_id=owner.id,
                event_id=event.id,
                contact_id=contact.id,
                channel=channel,
                status=status_value,
                title="HushGuard emergency alert",
                body=content,
                recipient_address=address,
            )
            db.add(notification)
            db.flush()
            if status_value == "QUEUED":
                totals["queued"] += 1
            else:
                totals["disabled"] += 1
                db.add(
                    NotificationDeliveryAttempt(
                        notification_id=notification.id,
                        provider=channel,
                        status="DISABLED",
                        error_code=(
                            "CONTACT_PUSH_UNSUPPORTED" if channel == "push"
                            else "CONTACT_UNVERIFIED" if not verified
                            else "PROVIDER_UNCONFIGURED" if not configured
                            else "RECIPIENT_UNAVAILABLE"
                        ),
                    )
                )
    devices = db.query(DeviceRegistration).filter(
        DeviceRegistration.user_id == owner.id,
        DeviceRegistration.active.is_(True),
    ).all()
    for device in devices:
        configured = provider_configured("push")
        notification = Notification(
            owner_id=owner.id,
            event_id=event.id,
            device_registration_id=device.id,
            channel="push",
            status="QUEUED" if configured else "DISABLED",
            title=f"HushGuard emergency alert ({event.risk_level})",
            body=f"Emergency event {event.id}.{map_link}",
        )
        db.add(notification)
        db.flush()
        if configured:
            totals["queued"] += 1
        else:
            totals["disabled"] += 1
            db.add(
                NotificationDeliveryAttempt(
                    notification_id=notification.id,
                    provider="fcm",
                    status="DISABLED",
                    error_code="PROVIDER_UNCONFIGURED",
                )
            )
    return totals


def queue_location_share_notifications(db: Session, owner: User, event: EmergencyEvent, session: LocationSharingSession) -> dict[str, int | list[str]]:
    queued_ids: list[str] = []
    disabled = 0
    contacts = (
        db.query(TrustedContact)
        .join(LocationSessionContact, LocationSessionContact.contact_id == TrustedContact.id)
        .filter(
            LocationSessionContact.session_id == session.id,
            TrustedContact.owner_id == owner.id,
        )
        .all()
    )
    for contact in contacts:
        for channel in contact.notification_channels or []:
            address = contact.phone_number_e164 if channel == "sms" else contact.email if channel == "email" else None
            verified = channel in (contact.verified_channels or [])
            configured = provider_configured(channel)
            status_value = "QUEUED" if channel != "push" and verified and configured and address else "DISABLED"
            notification = Notification(
                owner_id=owner.id,
                event_id=event.id,
                contact_id=contact.id,
                channel=channel,
                status=status_value,
                title="HushGuard location sharing started",
                body=f"Live location sharing is active for event {event.id}.",
                recipient_address=address,
            )
            db.add(notification)
            db.flush()
            if status_value == "QUEUED":
                queued_ids.append(notification.id)
            else:
                disabled += 1
                db.add(
                    NotificationDeliveryAttempt(
                        notification_id=notification.id,
                        provider=channel,
                        status="DISABLED",
                        error_code=(
                            "CONTACT_PUSH_UNSUPPORTED" if channel == "push"
                            else "CONTACT_UNVERIFIED" if not verified
                            else "PROVIDER_UNCONFIGURED" if not configured
                            else "RECIPIENT_UNAVAILABLE"
                        ),
                    )
                )
    return {"queued_ids": queued_ids, "queued": len(queued_ids), "disabled": disabled}


def deliver_notification_in_background(notification_id: str) -> None:
    db = SessionLocal()
    try:
        notification = db.get(Notification, notification_id)
        if notification is None or notification.status != "QUEUED":
            return
        registration = None
        if notification.device_registration_id:
            registration = db.get(DeviceRegistration, notification.device_registration_id)
        original_body = notification.body
        if notification.contact_id and notification.event_id and notification.channel in {"sms", "email"}:
            contact = db.get(TrustedContact, notification.contact_id)
            event = db.get(EmergencyEvent, notification.event_id)
            if contact and event:
                token = create_contact_action_token(event.owner_id, contact.id, event.id, contact.auth_version)
                alert_url = f"{settings.public_base_url.rstrip('/')}/contact/alerts/{event.id}#action_token={token}"
                notification.body = f"{original_body} Open event details: {alert_url}"
                active_session = (
                    db.query(LocationSharingSession)
                    .join(LocationSessionContact, LocationSessionContact.session_id == LocationSharingSession.id)
                    .filter(
                        LocationSharingSession.event_id == event.id,
                        LocationSharingSession.status == "ACTIVE",
                        LocationSharingSession.expires_at > datetime.now(UTC),
                        LocationSessionContact.contact_id == contact.id,
                    )
                    .first()
                )
                if active_session:
                    location = (
                        db.query(GPSLocation)
                        .filter(
                            GPSLocation.sharing_session_id == active_session.id,
                            GPSLocation.recorded_at >= active_session.started_at,
                        )
                        .order_by(GPSLocation.recorded_at.desc())
                        .first()
                    )
                    if location:
                        notification.body += f" Location: https://www.google.com/maps?q={location.latitude},{location.longitude}"
        result = deliver(notification, registration)
        notification.body = original_body
        if registration and result.error_code and any(
            marker in result.error_code.lower() for marker in ("unregistered", "notregistered", "invalidregistration")
        ):
            registration.active = False
            registration.updated_at = datetime.now(UTC)
        notification.status = result.status
        db.add(
            NotificationDeliveryAttempt(
                notification_id=notification.id,
                provider=result.provider,
                status=result.status,
                provider_message_id=result.message_id,
                error_code=result.error_code,
                attempted_at=datetime.now(UTC),
            )
        )
        db.commit()
    finally:
        db.close()


async def deliver_notification_and_broadcast(notification_id: str) -> None:
    await asyncio.to_thread(deliver_notification_in_background, notification_id)
    db = SessionLocal()
    try:
        notification = db.get(Notification, notification_id)
        if notification is None:
            return
        message = {
            "type": "notification.updated",
            "notification_id": notification.id,
            "status": notification.status,
            "updated_at": iso_utc(notification.updated_at),
        }
        await manager.publish(f"notifications:{notification.owner_id}", message)
        if notification.event_id:
            await manager.publish(f"emergency:{notification.event_id}", message)
    finally:
        db.close()


def run_notification_test(db: Session, user: User, registration: DeviceRegistration) -> Notification:
    notification = Notification(
        owner_id=user.id,
        device_registration_id=registration.id,
        channel="push",
        status="QUEUED",
        title="HushGuard test notification",
        body="Your device is configured to receive HushGuard push notifications.",
    )
    db.add(notification)
    db.flush()
    return notification


def notification_summary(notification: Notification) -> dict:
    return {
        "id": notification.id,
        "event_id": notification.event_id,
        "channel": notification.channel,
        "status": notification.status,
        "created_at": iso_utc(notification.created_at),
    }
