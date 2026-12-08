"""Integration tests: Profile, Trusted Contacts, Privacy/Consent, Evidence AES-GCM, and System Status."""

from __future__ import annotations

import io
import sqlite3
import uuid
import wave

import numpy as np
from fastapi.testclient import TestClient


def _register_and_auth_headers(client: TestClient, tag: str) -> tuple[dict[str, str], str]:
    email = f"{tag}-{uuid.uuid4().hex[:8]}@example.com"
    resp = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": "StrongIntegrationPassword!2026",
            "display_name": f"User {tag}",
        },
    )
    assert resp.status_code == 201
    data = resp.json()
    return {"Authorization": f"Bearer {data['access_token']}"}, data["user"]["id"]


def _make_wav_bytes(duration_s: float = 2.0, sr: int = 16000) -> bytes:
    samples = (np.sin(2.0 * np.pi * 220.0 * np.arange(int(duration_s * sr)) / sr) * 16000).astype(
        np.int16
    )
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(samples.tobytes())
    return buf.getvalue()


def test_profile_and_trusted_contacts_lifecycle(backend_client: TestClient) -> None:
    headers, _ = _register_and_auth_headers(backend_client, "prof")

    # Get & update profile
    me_prof = backend_client.get("/api/v1/users/me", headers=headers)
    assert me_prof.status_code == 200

    bad_prof = backend_client.put(
        "/api/v1/users/me",
        headers=headers,
        json={"phone_number_e164": "not-e164"},
    )
    assert bad_prof.status_code == 422

    upd_prof = backend_client.put(
        "/api/v1/users/me",
        headers=headers,
        json={
            "display_name": "Sam Integration",
            "phone_number_e164": "+14155550123",
            "locale": "en",
            "timezone": "Asia/Kolkata",
        },
    )
    assert upd_prof.status_code == 200
    assert upd_prof.json()["display_name"] == "Sam Integration"
    assert upd_prof.json()["timezone"] == "Asia/Kolkata"

    # Create trusted contact
    c1 = backend_client.post(
        "/api/v1/contacts",
        headers=headers,
        json={
            "display_name": "Alex Friend",
            "phone_number_e164": "+14155550199",
            "email": "alex@example.com",
            "relationship": "friend",
            "notification_channels": ["sms", "email"],
        },
    )
    assert c1.status_code == 201
    contact_id = c1.json()["id"]
    assert c1.json()["verified_channels"] == []

    # Duplicate phone rejected with 409
    dup_c = backend_client.post(
        "/api/v1/contacts",
        headers=headers,
        json={
            "display_name": "Alex Clone",
            "phone_number_e164": "+14155550199",
            "notification_channels": ["sms"],
        },
    )
    assert dup_c.status_code == 409

    # Missing Twilio/SMTP credentials returns honest 503 PROVIDER_UNCONFIGURED
    challenge = backend_client.post(
        f"/api/v1/contacts/{contact_id}/verification-challenge",
        headers=headers,
        json={"channel": "sms"},
    )
    assert challenge.status_code == 503
    assert challenge.json()["error"]["code"] == "PROVIDER_UNCONFIGURED"

    # Update & delete contact
    upd_c = backend_client.put(
        f"/api/v1/contacts/{contact_id}",
        headers=headers,
        json={
            "display_name": "Alex Updated",
            "phone_number_e164": "+14155550199",
            "email": "alex@example.com",
            "relationship": "sibling",
            "notification_channels": ["sms"],
        },
    )
    assert upd_c.status_code == 200
    assert upd_c.json()["display_name"] == "Alex Updated"

    del_c = backend_client.delete(f"/api/v1/contacts/{contact_id}", headers=headers)
    assert del_c.status_code == 204


def test_privacy_consent_and_aes_gcm_audio_evidence_encryption(
    backend_client: TestClient,
    migrated_backend_env: dict[str, str],
) -> None:
    from datetime import datetime, timezone

    headers, user_id = _register_and_auth_headers(backend_client, "priv")

    # Privacy settings update
    priv_upd = backend_client.put(
        "/api/v1/privacy/settings",
        headers=headers,
        json={"audio_retention_days": 5, "location_history_retention_days": 10},
    )
    assert priv_upd.status_code == 200
    assert priv_upd.json()["audio_retention_days"] == 5

    # Grant AUDIO_EVIDENCE consent
    consent = backend_client.post(
        "/api/v1/privacy/consent",
        headers=headers,
        json={
            "consent_type": "AUDIO_EVIDENCE",
            "granted": True,
            "policy_version": "1.0",
            "source": "web",
        },
    )
    assert consent.status_code == 201
    consent_id = consent.json()["id"]

    # Create an emergency event as user to link evidence
    now_z = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    em_resp = backend_client.post(
        "/api/v1/emergencies",
        headers={**headers, "Idempotency-Key": f"ev-{uuid.uuid4().hex[:12]}"},
        json={
            "source": "mobile_app",
            "source_event_id": str(uuid.uuid4()),
            "occurred_at": now_z,
            "detection": {
                "timestamp": now_z,
                "classification": "manual_sos",
                "confidence": 1.0,
                "risk_score": 1.0,
                "risk_level": "CRITICAL",
                "events": ["manual_sos"],
                "model_version": "web-manual-1.0",
            },
        },
    )
    assert em_resp.status_code == 201
    event_id = em_resp.json()["id"]

    # Upload WAV evidence -> encrypted at rest via AES-256-GCM
    wav_bytes = _make_wav_bytes(duration_s=2.0, sr=16000)
    up = backend_client.post(
        "/api/v1/evidence/upload",
        headers=headers,
        data={
            "event_id": event_id,
            "consent_record_id": consent_id,
            "captured_at": now_z,
            "duration_seconds": "2.0",
        },
        files={"file": ("clip.wav", wav_bytes, "audio/wav")},
    )
    assert up.status_code == 201
    ev_id = up.json()["id"]
    assert up.json()["encrypted"] is True

    # Verify stored file on disk is NOT plaintext WAV
    conn = sqlite3.connect(migrated_backend_env["db_path"])
    storage_key = conn.execute(
        "SELECT storage_key FROM audio_evidence WHERE id = ?", (ev_id,)
    ).fetchone()[0]
    conn.close()
    from pathlib import Path

    cipher_bytes = (Path(migrated_backend_env["evidence_dir"]) / storage_key).read_bytes()
    assert not cipher_bytes.startswith(b"RIFF")
    assert cipher_bytes != wav_bytes

    # Authorized download decrypts cleanly back to exact original WAV bytes
    dl = backend_client.get(f"/api/v1/evidence/{ev_id}?download=true", headers=headers)
    assert dl.status_code == 200
    assert dl.content == wav_bytes

    # Cross-user access returns 404
    other_headers, _ = _register_and_auth_headers(backend_client, "other")
    assert backend_client.get(f"/api/v1/evidence/{ev_id}", headers=other_headers).status_code == 404
    assert user_id
