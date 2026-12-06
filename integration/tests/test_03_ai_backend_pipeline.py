"""Integration tests: Real AI ONNX Inference -> Risk Engine -> Real Backend Ingestion."""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
import numpy as np
import pytest
from fastapi.testclient import TestClient

from integration.tests.conftest import AI_SERVICE_TOKEN


def _find_real_test_wav(ai_engine_dir: Path) -> Path | None:
    """Locate a real cached ESC-50 / RAVDESS WAV if present locally."""
    esc_dir = ai_engine_dir / "data" / "raw" / "esc50" / "ESC-50-master" / "audio"
    if esc_dir.exists():
        matches = sorted(esc_dir.glob("5-*.wav"))
        if matches:
            return matches[0]
    return None


def test_real_onnx_ai_api_and_false_positive_suppression(
    ai_fastapi_client: TestClient,
    component_paths: dict[str, Path],
) -> None:
    health = ai_fastapi_client.get("/health")
    assert health.status_code == 200
    assert health.json()["backend"] == "onnx"

    # Real silent signal must return silence and NOT trigger alert
    silence = np.zeros(32000, dtype=np.float32).tolist()
    r_sil = ai_fastapi_client.post(
        "/v1/analyze/waveform",
        json={"samples": silence, "sample_rate": 16000, "session_id": "fp-check"},
    )
    assert r_sil.status_code == 200
    sil_body = r_sil.json()
    assert sil_body["classification"] == "silence"
    assert sil_body["should_alert"] is False
    assert sil_body["risk_level"] == "NORMAL"

    # Real ESC-50 fold-5 WAV file if cached locally (no fake data)
    real_wav = _find_real_test_wav(component_paths["ai_engine"])
    if real_wav is not None:
        resp = ai_fastapi_client.post(
            "/v1/analyze/audio-file",
            files={"file": (real_wav.name, real_wav.read_bytes(), "audio/wav")},
            data={"session_id": "real-wav"},
        )
        assert resp.status_code == 200
        body = resp.json()
        for key in (
            "classification",
            "confidence",
            "risk_score",
            "risk_level",
            "detected_events",
            "timestamp",
            "model_version",
            "secondary_assessment_required",
            "reasons",
        ):
            assert key in body


def test_ai_engine_to_real_backend_ingestion_auth_and_idempotency(
    backend_client: TestClient,
    backend_asgi_transport: httpx.BaseTransport,
    ai_service,
) -> None:
    from hushguard_ai.audio.features import AcousticFeatures
    from hushguard_ai.audio.preprocessing import PreprocessedAudio
    from hushguard_ai.audio.vad import VadResult
    from hushguard_ai.config import TARGET_CLASSES
    from hushguard_ai.inference.classifier import ClassificationOutput
    from hushguard_ai.integration.backend_client import BackendEmergencyClient
    from hushguard_ai.risk.engine import RiskAssessmentEngine

    # Register target subject user in real backend
    email = f"aisubj-{uuid.uuid4().hex[:8]}@example.com"
    reg = backend_client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": "StrongIntegrationPassword!2026",
            "display_name": "AI Subject",
        },
    )
    assert reg.status_code == 201
    subject_user_id = reg.json()["user"]["id"]
    user_token = reg.json()["access_token"]

    # Grant EMERGENCY_NOTIFICATIONS consent so backend creates notification audit records
    consent_resp = backend_client.post(
        "/api/v1/privacy/consent",
        headers={"Authorization": f"Bearer {user_token}"},
        json={
            "consent_type": "EMERGENCY_NOTIFICATIONS",
            "granted": True,
            "policy_version": "1.0",
            "source": "web",
        },
    )
    assert consent_resp.status_code == 201

    # Helper building a ClassificationOutput backed by real ONNX output shape
    def _obs(cls_name: str, conf: float) -> ClassificationOutput:
        probs = {c: 0.005 for c in TARGET_CLASSES}
        probs[cls_name] = conf
        s = sum(probs.values())
        probs = {k: v / s for k, v in probs.items()}
        dummy = np.zeros(1600, dtype=np.float32)
        return ClassificationOutput(
            classification=cls_name,
            confidence=conf,
            probabilities=probs,
            vad=VadResult(True, True, 0.7, 0.6, -18.0, -14.0, 4.0),
            features=AcousticFeatures(
                np.zeros((1, 64, 126), dtype=np.float32),
                np.zeros((3, 40, 126), dtype=np.float32),
                1200.0,
                2800.0,
                0.08,
                4.0,
                -18.0,
                False,
            ),
            preprocessed=PreprocessedAudio(dummy, dummy, 16000, 0.1, -18.0, 0.3, 0.01, False),
            backend=ai_service.classifier.backend,
            model_version=ai_service.classifier.model_version,
        )

    risk_engine = RiskAssessmentEngine(ai_service.config)
    t0 = datetime.now(timezone.utc) - timedelta(seconds=5)

    # Single shout -> MUST NOT trigger alert or send to backend
    single_shout = risk_engine.evaluate(_obs("shouting", 0.94), timestamp=t0)
    assert single_shout.should_alert is False

    client_valid = BackendEmergencyClient(
        base_url="http://backend.local",
        ai_engine_token=AI_SERVICE_TOKEN,
        transport=backend_asgi_transport,
    )
    non_alert_res = client_valid.submit_if_alert(single_shout, subject_user_id=subject_user_id)
    assert non_alert_res.submitted is False

    # Sustained screaming -> reaches HIGH/CRITICAL alert and submits to real backend
    risk_engine.reset()
    risk_engine.evaluate(_obs("screaming", 0.90), timestamp=t0)
    alert_assessment = risk_engine.evaluate(
        _obs("screaming", 0.93), timestamp=t0 + timedelta(seconds=1.5)
    )
    assert alert_assessment.should_alert is True

    # Wrong AI token rejected with 403
    client_bad = BackendEmergencyClient(
        base_url="http://backend.local",
        ai_engine_token="wrong-token",
        transport=backend_asgi_transport,
    )
    with pytest.raises(httpx.HTTPStatusError) as exc_info:
        client_bad.submit_if_alert(alert_assessment, subject_user_id=subject_user_id)
    assert exc_info.value.response.status_code == 403

    # Valid AI service token creates 201 emergency in real DB
    event_uuid = uuid.uuid4()
    created = client_valid.submit_if_alert(
        alert_assessment,
        subject_user_id=subject_user_id,
        source_event_id=event_uuid,
    )
    assert created.submitted is True
    assert created.status_code == 201
    assert created.response_body is not None
    assert created.response_body["source"] == "ai_engine"
    assert created.response_body["status"] == "OPEN"
    assert created.response_body["detection"]["classification"] == "screaming"

    # Exact replay returns 200 idempotently
    replay = client_valid.submit_if_alert(
        alert_assessment,
        subject_user_id=subject_user_id,
        source_event_id=event_uuid,
    )
    assert replay.status_code == 200
    assert replay.response_body["id"] == created.response_body["id"]

    # Same source_event_id with modified payload returns 409 DUPLICATE_EVENT
    modified = risk_engine.evaluate(
        _obs("glass_breaking", 0.91), timestamp=t0 + timedelta(seconds=3.0)
    )
    with pytest.raises(httpx.HTTPStatusError) as dup_exc:
        client_valid.submit_if_alert(
            modified,
            subject_user_id=subject_user_id,
            source_event_id=event_uuid,
            force=True,
        )
    assert dup_exc.value.response.status_code == 409
    assert dup_exc.value.response.json()["error"]["code"] == "DUPLICATE_EVENT"
    client_valid.close()
    client_bad.close()
