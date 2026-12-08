"""Security and abuse-limit regression tests for the standalone AI API."""

from __future__ import annotations

import asyncio
import io
import time
from datetime import datetime, timedelta, timezone

import numpy as np
import pytest
import soundfile as sf
from fastapi.testclient import TestClient
from pydantic import ValidationError

from hushguard_ai.config import EngineConfig
from hushguard_ai.integration.api import (
    HushGuardAIService,
    RequestBodyLimitMiddleware,
    SessionCapacityError,
    WaveformAnalyzeRequest,
    create_app,
)
from tests.conftest import make_classification_output, make_harmonic_tone


ALICE_TOKEN = "alice-token-0123456789-abcdefghijklmnopqrstuvwxyz"
BOB_TOKEN = "bob-token-0123456789-abcdefghijklmnopqrstuvwxyz"


class _Classifier:
    backend = "onnx"
    model_version = "test"

    def predict_waveform(self, waveform: np.ndarray, sample_rate: int):
        return make_classification_output("normal_speech", 0.95)


def _service(engine_config: EngineConfig, **kwargs) -> HushGuardAIService:
    return HushGuardAIService(classifier=_Classifier(), config=engine_config, **kwargs)


def _audio_file(duration: float = 1.0) -> bytes:
    buffer = io.BytesIO()
    samples = make_harmonic_tone(duration_s=duration, sr=16000)
    sf.write(buffer, samples, 16000, format="WAV")
    return buffer.getvalue()


def test_every_service_route_requires_a_valid_bearer(engine_config: EngineConfig) -> None:
    app = create_app(_service(engine_config), credentials={"alice": ALICE_TOKEN})
    client = TestClient(app)
    payload = {"samples": [0.0] * 32000, "sample_rate": 16000}

    responses = [
        client.get("/health"),
        client.post("/v1/analyze/waveform", json=payload),
        client.post("/v1/stream/chunk", json=payload),
        client.post("/v1/stream/reset?session_id=default"),
        client.post(
            "/v1/analyze/audio-file",
            files={"file": ("audio.wav", _audio_file(), "audio/wav")},
        ),
    ]
    assert all(response.status_code == 401 for response in responses)
    assert client.get("/openapi.json").status_code == 404

    denied = client.get("/health", headers={"Authorization": "Bearer wrong-token"})
    assert denied.status_code == 401


def test_session_state_is_scoped_to_authenticated_owner(engine_config: EngineConfig) -> None:
    service = _service(engine_config)
    app = create_app(service, credentials={"alice": ALICE_TOKEN, "bob": BOB_TOKEN})
    client = TestClient(app)
    samples = make_harmonic_tone(duration_s=2.0, sr=16000).tolist()

    created = client.post(
        "/v1/analyze/waveform",
        json={"samples": samples, "sample_rate": 16000, "session_id": "shared-name"},
        headers={"Authorization": f"Bearer {ALICE_TOKEN}"},
    )
    assert created.status_code == 200
    assert ("alice", "shared-name") in service._sessions

    bob_reset = client.post(
        "/v1/stream/reset?session_id=shared-name",
        headers={"Authorization": f"Bearer {BOB_TOKEN}"},
    )
    assert bob_reset.status_code == 404
    assert ("alice", "shared-name") in service._sessions
    assert ("bob", "shared-name") not in service._sessions


def test_session_count_is_bounded_and_idle_sessions_expire(engine_config: EngineConfig) -> None:
    service = _service(engine_config, max_sessions=1, session_ttl_seconds=0.01)
    service.get_session("alice", "one")
    with pytest.raises(SessionCapacityError):
        service.get_session("bob", "two")

    time.sleep(0.02)
    service.get_session("bob", "two")
    assert ("alice", "one") not in service._sessions
    assert ("bob", "two") in service._sessions


def test_one_owner_cannot_consume_another_owners_session_quota(engine_config: EngineConfig) -> None:
    service = _service(engine_config, max_sessions=2, max_sessions_per_owner=1)
    service.get_session("alice", "one")
    with pytest.raises(SessionCapacityError):
        service.get_session("alice", "two")
    service.get_session("bob", "one")
    assert len(service._sessions) == 2


def test_body_size_limit_rejects_chunked_or_declared_oversize(engine_config: EngineConfig) -> None:
    app = create_app(
        _service(engine_config),
        credentials={"alice": ALICE_TOKEN},
        max_request_body_bytes=1024,
    )
    client = TestClient(app)
    headers = {"Authorization": f"Bearer {ALICE_TOKEN}", "Content-Type": "application/json"}

    declared = client.post("/health", content=b"x" * 1025, headers=headers)
    assert declared.status_code == 413

    async def exercise_chunked_body() -> list[dict]:
        messages = iter(
            [
                {"type": "http.request", "body": b"x" * 700, "more_body": True},
                {"type": "http.request", "body": b"y" * 400, "more_body": False},
            ]
        )
        sent: list[dict] = []

        async def receive() -> dict:
            return next(messages)

        async def send(message: dict) -> None:
            sent.append(message)

        async def app(scope: dict, receive_fn, send_fn) -> None:
            raise AssertionError("Oversize request must be rejected before the endpoint.")

        middleware = RequestBodyLimitMiddleware(app, max_bytes=1024)
        await middleware({"type": "http", "headers": []}, receive, send)
        return sent

    chunked_response = asyncio.run(exercise_chunked_body())
    assert chunked_response[0]["status"] == 413


def test_audio_upload_size_and_decoded_duration_are_bounded(engine_config: EngineConfig) -> None:
    headers = {"Authorization": f"Bearer {ALICE_TOKEN}"}
    too_small_limit = TestClient(
        create_app(
            _service(engine_config),
            credentials={"alice": ALICE_TOKEN},
            max_audio_file_bytes=64,
        )
    )
    size_response = too_small_limit.post(
        "/v1/analyze/audio-file",
        files={"file": ("audio.wav", _audio_file(), "audio/wav")},
        headers=headers,
    )
    assert size_response.status_code == 413

    duration_limit = TestClient(
        create_app(
            _service(engine_config),
            credentials={"alice": ALICE_TOKEN},
            max_audio_duration_seconds=0.5,
        )
    )
    duration_response = duration_limit.post(
        "/v1/analyze/audio-file",
        files={"file": ("audio.wav", _audio_file(1.0), "audio/wav")},
        headers=headers,
    )
    assert duration_response.status_code == 413


def test_waveform_schema_enforces_sample_duration_and_amplitude() -> None:
    with pytest.raises(ValidationError, match="duration"):
        WaveformAnalyzeRequest(samples=[0.0] * 96_001, sample_rate=16000)
    with pytest.raises(ValidationError, match="normalized"):
        WaveformAnalyzeRequest(samples=[1.1] * 160, sample_rate=16000)
    with pytest.raises(ValidationError):
        WaveformAnalyzeRequest(samples=[float("nan")] * 160, sample_rate=16000)


def test_waveform_timestamp_is_checked_then_server_timestamp_is_used(engine_config: EngineConfig) -> None:
    app = create_app(_service(engine_config), credentials={"alice": ALICE_TOKEN})
    client = TestClient(app)
    auth = {"Authorization": f"Bearer {ALICE_TOKEN}"}
    samples = make_harmonic_tone(duration_s=2.0, sr=16000).tolist()

    too_future = client.post(
        "/v1/analyze/waveform",
        json={
            "samples": samples,
            "sample_rate": 16000,
            "timestamp": (datetime.now(timezone.utc) + timedelta(minutes=2)).isoformat(),
        },
        headers=auth,
    )
    assert too_future.status_code == 422

    accepted = client.post(
        "/v1/analyze/waveform",
        json={
            "samples": samples,
            "sample_rate": 16000,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        },
        headers=auth,
    )
    assert accepted.status_code == 200
    result_time = datetime.fromisoformat(accepted.json()["timestamp"].replace("Z", "+00:00"))
    assert abs((datetime.now(timezone.utc) - result_time).total_seconds()) < 5
