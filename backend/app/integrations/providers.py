import smtplib
from dataclasses import dataclass
from email.message import EmailMessage
from pathlib import Path
from typing import Any

from app.core.config import settings
from app.core.crypto import decode_aes256_key
from app.core.time import utc_now
from app.models import DeviceRegistration, Notification
from app.services.evidence import decrypt_device_token


@dataclass
class DeliveryResult:
    configured: bool
    status: str
    provider: str
    message_id: str | None = None
    error_code: str | None = None


def provider_configured(channel: str) -> bool:
    if channel == "sms":
        return bool(settings.twilio_account_sid and settings.twilio_auth_token and settings.twilio_from_number)
    if channel == "email":
        return bool(settings.smtp_host and settings.smtp_from_address)
    if channel == "push":
        return bool(settings.firebase_credentials_path and Path(settings.firebase_credentials_path).is_file())
    return False


def _send_sms(recipient: str, body: str) -> DeliveryResult:
    if not provider_configured("sms"):
        return DeliveryResult(False, "DISABLED", "twilio", error_code="PROVIDER_UNCONFIGURED")
    try:
        from twilio.rest import Client

        client = Client(settings.twilio_account_sid.get_secret_value(), settings.twilio_auth_token.get_secret_value())
        message = client.messages.create(body=body, from_=settings.twilio_from_number, to=recipient)
        return DeliveryResult(True, "SENT", "twilio", message_id=message.sid)
    except Exception as exc:  # provider exceptions must not leak credentials or recipient data
        return DeliveryResult(True, "FAILED", "twilio", error_code=type(exc).__name__[:80])


def _send_email(recipient: str, title: str, body: str) -> DeliveryResult:
    if not provider_configured("email"):
        return DeliveryResult(False, "DISABLED", "smtp", error_code="PROVIDER_UNCONFIGURED")
    message = EmailMessage()
    message["Subject"] = title
    message["From"] = settings.smtp_from_address
    message["To"] = recipient
    message.set_content(body)
    try:
        with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=10) as server:
            server.starttls()
            if settings.smtp_username and settings.smtp_password:
                server.login(settings.smtp_username.get_secret_value(), settings.smtp_password.get_secret_value())
            server.send_message(message)
        return DeliveryResult(True, "SENT", "smtp")
    except Exception as exc:
        return DeliveryResult(True, "FAILED", "smtp", error_code=type(exc).__name__[:80])


def _send_push(registration: DeviceRegistration, title: str, body: str) -> DeliveryResult:
    if not provider_configured("push"):
        return DeliveryResult(False, "DISABLED", "fcm", error_code="PROVIDER_UNCONFIGURED")
    try:
        import firebase_admin
        from firebase_admin import credentials, messaging

        try:
            app = firebase_admin.get_app("hushguard")
        except ValueError:
            app = firebase_admin.initialize_app(
                credentials.Certificate(settings.firebase_credentials_path),
                name="hushguard",
            )
        token = decrypt_device_token(registration.token_ciphertext)
        response = messaging.send(
            messaging.Message(
                notification=messaging.Notification(title=title, body=body),
                token=token,
            ),
            app=app,
        )
        return DeliveryResult(True, "SENT", "fcm", message_id=response)
    except Exception as exc:
        code = type(exc).__name__[:80]
        return DeliveryResult(True, "FAILED", "fcm", error_code=code)


def deliver(notification: Notification, registration: DeviceRegistration | None = None) -> DeliveryResult:
    if notification.channel == "sms":
        if not notification.recipient_address:
            return DeliveryResult(False, "DISABLED", "twilio", error_code="RECIPIENT_UNAVAILABLE")
        return _send_sms(notification.recipient_address, notification.body)
    if notification.channel == "email":
        if not notification.recipient_address:
            return DeliveryResult(False, "DISABLED", "smtp", error_code="RECIPIENT_UNAVAILABLE")
        return _send_email(notification.recipient_address, notification.title, notification.body)
    if notification.channel == "push":
        if registration is None:
            return DeliveryResult(False, "DISABLED", "fcm", error_code="DEVICE_UNAVAILABLE")
        return _send_push(registration, notification.title, notification.body)
    return DeliveryResult(False, "DISABLED", notification.channel, error_code="UNSUPPORTED_CHANNEL")


def send_verification_code(channel: str, recipient: str, code: str) -> DeliveryResult:
    message = f"Your HushGuard contact verification code is {code}. It expires in 10 minutes."
    if channel == "sms":
        return _send_sms(recipient, message)
    if channel == "email":
        return _send_email(recipient, "HushGuard contact verification", message)
    return DeliveryResult(False, "DISABLED", channel, error_code="UNSUPPORTED_CHANNEL")
