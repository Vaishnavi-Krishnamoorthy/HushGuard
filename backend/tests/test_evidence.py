import base64
import wave
from datetime import UTC, datetime
from io import BytesIO

import pytest
from cryptography.exceptions import InvalidTag
from pydantic import SecretStr
from app.core.crypto import decrypt_bytes, encrypt_bytes
from app.core.config import settings
from tests.conftest import authorize, register_user
from tests.test_emergencies import emergency_payload


def wav_bytes(duration_seconds: int = 2) -> bytes:
    buffer = BytesIO()
    with wave.open(buffer, "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(8000)
        out.writeframes(b"\x00\x00" * 8000 * duration_seconds)
    return buffer.getvalue()


def test_aes_gcm_round_trip_and_authentication():
    key = bytes(range(32))
    plaintext = b"short audio evidence"
    encrypted = encrypt_bytes(plaintext, key, b"evidence-id")
    assert encrypted != plaintext
    assert decrypt_bytes(encrypted, key, b"evidence-id") == plaintext
    with pytest.raises(InvalidTag):
        decrypt_bytes(encrypted, key, b"wrong-id")


def test_upload_download_and_audio_access_control(client, monkeypatch, tmp_path):
    key = base64.b64encode(bytes(range(32))).decode()
    monkeypatch.setattr(settings, "audio_encryption_key", SecretStr(key))
    monkeypatch.setattr(settings, "evidence_storage_dir", str(tmp_path))
    account = register_user(client)
    authorize(client, account["access_token"])
    consent = client.post(
        "/api/v1/privacy/consent",
        json={"consent_type": "AUDIO_EVIDENCE", "granted": True, "policy_version": "1.0", "source": "mobile_app"},
    ).json()
    event = client.post(
        "/api/v1/emergencies",
        json=emergency_payload(),
        headers={"Idempotency-Key": "audio-event"},
    ).json()
    captured_at = datetime.now(UTC).isoformat()
    uploaded = client.post(
        "/api/v1/evidence/upload",
        data={
            "event_id": event["id"],
            "consent_record_id": consent["id"],
            "captured_at": captured_at,
            "duration_seconds": "2",
        },
        files={"file": ("clip.wav", wav_bytes(), "audio/wav")},
    )
    assert uploaded.status_code == 201, uploaded.text
    evidence_id = uploaded.json()["id"]
    assert uploaded.json()["encrypted"] is True

    download = client.get(f"/api/v1/evidence/{evidence_id}?download=true")
    assert download.status_code == 200
    assert download.content == wav_bytes()
    assert download.headers["cache-control"] == "no-store"

    other = register_user(client, "other@example.com")
    authorize(client, other["access_token"])
    assert client.get(f"/api/v1/evidence/{evidence_id}").status_code == 404
