"""Tests for FastAPI microservice and HushGuard backend API contract compatibility."""

from __future__ import annotations

import io
import uuid
from datetime import datetime, timedelta, timezone

import httpx
import numpy as np
import soundfile as sf
from fastapi.testclient import TestClient

from hushguard_ai.config import AI_ENGINE_ROOT, EngineConfig
from hushguard_ai.inference.classifier import AcousticClassifier
from hushguard_ai.integration.api import HushGuardAIService, create_app
from hushguard_ai.integration.backend_client import BackendEmergencyClient, build_emergency_payload
from hushguard_ai.integration.schemas import AcousticAnalysisResponse
from hushguard_ai.risk.engine import RiskAssessmentEngine
from tests.conftest import make_classification_output, make_harmonic_tone


def test_structured_response_and_backend_contract_compatibility() -> None:
    engine = RiskAssessmentEngine()
    t0 = datetime(2026, 12, 6, 10, 30, 0, tzinfo=timezone.utc)

    engine.evaluate(make_classification_output("screaming", 0.91), timestamp=t0)
    assessment = engine.evaluate(
        make_classification_output("screaming", 0.93),
        timestamp=t0 + timedelta(seconds=2),
    )

    api_resp = AcousticAnalysisResponse.from_assessment(assessment)
    dumped = api_resp.model_dump()
    for required_key in (
        "classification",
        "confidence",
        "risk_score",
        "risk_level",
        "detected_events",
        "timestamp",
        "model_version",
        "secondary_assessment_required",
    ):
        assert required_key in dumped
    assert dumped["timestamp"].endswith("Z")

    user_id = uuid.uuid4()
    source_event_id = uuid.uuid4()
    backend_payload = build_emergency_payload(
        assessment=assessment,
        subject_user_id=user_id,
        source_event_id=source_event_id,
    ).model_dump(mode="json", exclude_none=True)

    # Exact schema expected by backend/app/schemas.py EmergencyCreateIn & DetectionIn (extra='forbid')
    assert backend_payload["source"] == "ai_engine"
    assert backend_payload["subject_user_id"] == str(user_id)
    assert backend_payload["source_event_id"] == str(source_event_id)
    assert set(backend_payload["detection"].keys()) == {
        "timestamp",
        "classification",
        "confidence",
        "risk_score",
        "risk_level",
        "events",
        "model_version",
    }


def test_backend_client_dispatches_only_on_alert() -> None:
    captured_requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured_requests.append(request)
        return httpx.Response(201, json={"id": str(uuid.uuid4()), "status": "OPEN"})

    transport = httpx.MockTransport(handler)
    client = BackendEmergencyClient(
        base_url="http://localhost:8000",
        ai_engine_token="test-ai-service-token",
        transport=transport,
    )

    engine = RiskAssessmentEngine()
    t0 = datetime(2026, 12, 6, 10, 30, 0, tzinfo=timezone.utc)
    user_id = uuid.uuid4()

    # Single shout -> should NOT call backend
    single_shout = engine.evaluate(make_classification_output("shouting", 0.92), timestamp=t0)
    res1 = client.submit_if_alert(single_shout, subject_user_id=user_id)
    assert res1.submitted is False
    assert len(captured_requests) == 0

    # Two screaming episodes separated by observed quiet -> MUST dispatch with credentials.
    engine.reset()
    engine.evaluate(make_classification_output("screaming", 0.91), timestamp=t0)
    engine.evaluate(
        make_classification_output(
            "silence", 0.98, raw_rms=0.001, has_activity=False, is_near_silent=True
        ),
        timestamp=t0 + timedelta(seconds=4),
        evidence_start=t0 + timedelta(seconds=2),
        evidence_end=t0 + timedelta(seconds=4),
    )
    alert_assessment = engine.evaluate(
        make_classification_output("screaming", 0.94),
        timestamp=t0 + timedelta(seconds=6),
        evidence_start=t0 + timedelta(seconds=4),
        evidence_end=t0 + timedelta(seconds=6),
    )
    res2 = client.submit_if_alert(alert_assessment, subject_user_id=user_id)
    assert res2.submitted is True
    assert res2.status_code == 201
    assert len(captured_requests) == 1
    req = captured_requests[0]
    assert req.url.path == "/api/v1/emergencies"
    assert req.headers["Authorization"] == "Bearer test-ai-service-token"
    assert req.headers["Idempotency-Key"].startswith("ai-")
    client.close()


def test_fastapi_ai_service_endpoints(engine_config: EngineConfig) -> None:
    onnx_path = AI_ENGINE_ROOT / "models" / "hushguard_cnn.onnx"
    assert onnx_path.exists()

    clf = AcousticClassifier(model_path=onnx_path, config=engine_config, backend="onnx")
    token = "test-user-token-0123456789-abcdefgh"
    headers = {"Authorization": f"Bearer {token}"}
    app = create_app(
        HushGuardAIService(classifier=clf, config=engine_config),
        credentials={"test-user": token},
    )
    client = TestClient(app)

    health = client.get("/health", headers=headers)
    assert health.status_code == 200
    assert health.json()["backend"] == "onnx"

    tone = make_harmonic_tone(duration_s=2.0, sr=16000, f0=220.0, amplitude=0.2)
    resp = client.post(
        "/v1/analyze/waveform",
        json={"samples": tone.tolist(), "sample_rate": 16000, "session_id": "s1"},
        headers=headers,
    )
    assert resp.status_code == 200
    body = resp.json()
    assert "classification" in body
    assert "secondary_assessment_required" in body
    assert body["timestamp"].endswith("Z")

    buf = io.BytesIO()
    sf.write(buf, tone, 16000, format="WAV")
    buf.seek(0)
    file_resp = client.post(
        "/v1/analyze/audio-file",
        files={"file": ("sample.wav", buf.read(), "audio/wav")},
        data={"session_id": "s2"},
        headers=headers,
    )
    assert file_resp.status_code == 200

    reset_resp = client.post("/v1/stream/reset?session_id=s1", headers=headers)
    assert reset_resp.status_code == 200
