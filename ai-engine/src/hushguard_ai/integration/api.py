"""Authenticated standalone FastAPI service for the HushGuard acoustic engine."""

from __future__ import annotations

import hmac
import json
import os
import tempfile
import threading
import time
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from typing import Any

import numpy as np
import soundfile as sf
from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, Query, UploadFile
from pydantic import BaseModel, Field, FiniteFloat, model_validator
from starlette.responses import JSONResponse

from hushguard_ai.audio.streaming import AudioStreamProcessor
from hushguard_ai.config import EngineConfig
from hushguard_ai.inference.classifier import AcousticClassifier
from hushguard_ai.integration.schemas import AcousticAnalysisResponse
from hushguard_ai.risk.engine import RiskAssessmentEngine


MAX_WAVEFORM_SAMPLES = 480_000  # 5 seconds at the API's maximum accepted rate.
MAX_WAVEFORM_DURATION_SECONDS = 5.0
MAX_AUDIO_FILE_BYTES = 10 * 1024 * 1024
MAX_AUDIO_DURATION_SECONDS = 10.0
MAX_REQUEST_BODY_BYTES = 12 * 1024 * 1024
MAX_TIMESTAMP_SKEW_SECONDS = 30.0
MAX_SESSION_COUNT = 128
MAX_SESSIONS_PER_OWNER = 16
SESSION_IDLE_TTL_SECONDS = 30 * 60


class WaveformAnalyzeRequest(BaseModel):
    samples: list[FiniteFloat] = Field(
        min_length=160,
        max_length=MAX_WAVEFORM_SAMPLES,
    )
    sample_rate: int = Field(default=16000, ge=8000, le=96000)
    session_id: str = Field(default="default", min_length=1, max_length=128)
    # Retained for clients that already send it. The server validates this value,
    # then uses its own receive time for risk evaluation.
    timestamp: datetime | None = None

    @model_validator(mode="after")
    def validate_waveform(self) -> "WaveformAnalyzeRequest":
        duration = len(self.samples) / self.sample_rate
        if duration > MAX_WAVEFORM_DURATION_SECONDS:
            raise ValueError("Waveform duration exceeds the 5-second API limit.")
        if any(sample < -1.0 or sample > 1.0 for sample in self.samples):
            raise ValueError("Waveform samples must be normalized to [-1, 1].")
        return self


class SessionCapacityError(RuntimeError):
    """Raised when all bounded session slots are currently occupied."""


@dataclass(slots=True)
class SessionState:
    stream: AudioStreamProcessor
    risk: RiskAssessmentEngine
    lock: threading.RLock = field(default_factory=threading.RLock)


@dataclass(slots=True)
class _SessionEntry:
    state: SessionState
    last_access: float


class HushGuardAIService:
    """Orchestrates classifier, bounded per-owner sessions, and risk assessment."""

    def __init__(
        self,
        classifier: AcousticClassifier | None = None,
        config: EngineConfig | None = None,
        *,
        max_sessions: int = MAX_SESSION_COUNT,
        max_sessions_per_owner: int = MAX_SESSIONS_PER_OWNER,
        session_ttl_seconds: float = SESSION_IDLE_TTL_SECONDS,
    ) -> None:
        if max_sessions < 1 or max_sessions_per_owner < 1 or session_ttl_seconds <= 0:
            raise ValueError("Session count and expiry limits must be positive.")
        self.config = config or EngineConfig.from_json()
        self.classifier = classifier or AcousticClassifier(config=self.config)
        self.max_sessions = max_sessions
        self.max_sessions_per_owner = max_sessions_per_owner
        self.session_ttl_seconds = session_ttl_seconds
        self._sessions: dict[tuple[str, str], _SessionEntry] = {}
        self._sessions_lock = threading.RLock()

    def _expire_sessions(self, now: float) -> None:
        expired = [
            key
            for key, entry in self._sessions.items()
            if now - entry.last_access > self.session_ttl_seconds
        ]
        for key in expired:
            del self._sessions[key]

    def get_session(self, owner_id: str, session_id: str) -> SessionState:
        key = (owner_id, session_id)
        now = time.monotonic()
        with self._sessions_lock:
            self._expire_sessions(now)
            entry = self._sessions.get(key)
            if entry is None:
                owner_count = sum(1 for session_owner, _ in self._sessions if session_owner == owner_id)
                if owner_count >= self.max_sessions_per_owner:
                    raise SessionCapacityError("The owner has reached the active session limit.")
                if len(self._sessions) >= self.max_sessions:
                    raise SessionCapacityError("The service has reached its active session limit.")
                entry = _SessionEntry(
                    state=SessionState(
                        AudioStreamProcessor(self.config.audio),
                        RiskAssessmentEngine(self.config),
                    ),
                    last_access=now,
                )
                self._sessions[key] = entry
            else:
                entry.last_access = now
            return entry.state

    def reset_session(self, owner_id: str, session_id: str) -> bool:
        key = (owner_id, session_id)
        now = time.monotonic()
        with self._sessions_lock:
            self._expire_sessions(now)
            entry = self._sessions.get(key)
            if entry is None:
                return False
            entry.last_access = now
            state = entry.state
        with state.lock:
            state.stream.reset()
            state.risk.reset()
        return True

    def analyze_window(
        self,
        waveform: np.ndarray,
        sample_rate: int,
        session_id: str = "default",
        timestamp: datetime | None = None,
        *,
        owner_id: str = "local",
        evidence_start: datetime | None = None,
        evidence_end: datetime | None = None,
    ) -> AcousticAnalysisResponse:
        state = self.get_session(owner_id, session_id)
        server_now = datetime.now(timezone.utc)
        event_time = timestamp or server_now
        duration = min(
            self.config.audio.window_seconds,
            len(waveform) / sample_rate if sample_rate > 0 else 0.0,
        )
        interval_end = evidence_end or event_time
        interval_start = evidence_start or (interval_end - timedelta(seconds=duration))
        with state.lock:
            pred = self.classifier.predict_waveform(waveform, sample_rate=sample_rate)
            assessment = state.risk.evaluate(
                pred,
                timestamp=event_time,
                evidence_start=interval_start,
                evidence_end=interval_end,
            )
        return AcousticAnalysisResponse.from_assessment(assessment)

    def analyze_stream_chunk(
        self,
        chunk: np.ndarray,
        sample_rate: int,
        session_id: str = "default",
        *,
        owner_id: str = "local",
    ) -> list[AcousticAnalysisResponse]:
        if len(chunk) > MAX_WAVEFORM_SAMPLES:
            raise ValueError("Stream chunk exceeds the sample limit.")
        state = self.get_session(owner_id, session_id)
        received_at = datetime.now(timezone.utc)
        results: list[AcousticAnalysisResponse] = []
        with state.lock:
            windows = state.stream.push_chunk(chunk, sample_rate=sample_rate)
            stream_end_seconds = state.stream.total_duration_seconds
            for win in windows:
                lag_seconds = max(0.0, stream_end_seconds - win.end_offset_seconds)
                end_time = received_at - timedelta(seconds=lag_seconds)
                start_time = end_time - timedelta(seconds=self.config.audio.window_seconds)
                pred = self.classifier.predict_waveform(win.waveform, sample_rate=win.sample_rate)
                assessment = state.risk.evaluate(
                    pred,
                    timestamp=end_time,
                    evidence_start=start_time,
                    evidence_end=end_time,
                )
                results.append(AcousticAnalysisResponse.from_assessment(assessment))
        return results


class RequestBodyLimitMiddleware:
    """Enforce an actual body cap while spooling bodies larger than 1 MiB to disk."""

    def __init__(self, app: Any, max_bytes: int) -> None:
        self.app = app
        self.max_bytes = max_bytes

    async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> None:
        if scope.get("type") != "http":
            await self.app(scope, receive, send)
            return

        content_length = next(
            (value for name, value in scope.get("headers", []) if name.lower() == b"content-length"),
            None,
        )
        if content_length is not None:
            try:
                if int(content_length) > self.max_bytes:
                    await JSONResponse(
                        status_code=413,
                        content={"detail": "Request body exceeds the configured size limit."},
                    )(scope, receive, send)
                    return
            except ValueError:
                await JSONResponse(
                    status_code=400, content={"detail": "Invalid Content-Length header."}
                )(scope, receive, send)
                return

        body_file = tempfile.SpooledTemporaryFile(max_size=1024 * 1024, mode="w+b")
        body_size = 0
        try:
            while True:
                message = await receive()
                if message["type"] == "http.disconnect":
                    return
                if message["type"] != "http.request":
                    continue
                body = message.get("body", b"")
                body_size += len(body)
                if body_size > self.max_bytes:
                    await JSONResponse(
                        status_code=413,
                        content={"detail": "Request body exceeds the configured size limit."},
                    )(scope, receive, send)
                    return
                body_file.write(body)
                if not message.get("more_body", False):
                    break

            body_file.seek(0)
            body_sent = False

            async def replay_receive() -> dict[str, Any]:
                nonlocal body_sent
                if body_sent:
                    return {"type": "http.disconnect"}
                chunk = body_file.read(64 * 1024)
                more = body_file.tell() < body_size
                body_sent = not more
                return {"type": "http.request", "body": chunk, "more_body": more}

            await self.app(scope, replay_receive, send)
        finally:
            body_file.close()


def _load_credentials(credentials: Mapping[str, str] | None) -> dict[str, str]:
    if credentials is None:
        raw = os.environ.get("HUSHGUARD_AI_API_TOKENS", "")
        if not raw:
            raise RuntimeError("HUSHGUARD_AI_API_TOKENS must be configured before startup.")
        try:
            parsed = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise RuntimeError("HUSHGUARD_AI_API_TOKENS must be a JSON object.") from exc
        credentials = parsed
    if not isinstance(credentials, Mapping) or not credentials:
        raise RuntimeError("At least one per-user AI API credential must be configured.")

    validated: dict[str, str] = {}
    tokens: set[str] = set()
    for owner, token in credentials.items():
        if not isinstance(owner, str) or not owner.strip() or len(owner) > 128:
            raise RuntimeError("AI API credential owners must be nonempty identifiers up to 128 chars.")
        if not isinstance(token, str) or len(token) < 32:
            raise RuntimeError("Each AI API bearer token must contain at least 32 characters.")
        if token in tokens:
            raise RuntimeError("Each AI API bearer token must map to exactly one owner.")
        validated[owner] = token
        tokens.add(token)
    return validated


def create_app(
    service: HushGuardAIService | None = None,
    *,
    credentials: Mapping[str, str] | None = None,
    max_request_body_bytes: int = MAX_REQUEST_BODY_BYTES,
    max_audio_file_bytes: int = MAX_AUDIO_FILE_BYTES,
    max_audio_duration_seconds: float = MAX_AUDIO_DURATION_SECONDS,
) -> FastAPI:
    if max_request_body_bytes < 1 or max_audio_file_bytes < 1 or max_audio_duration_seconds <= 0:
        raise ValueError("Request and audio limits must be positive.")
    owner_tokens = _load_credentials(credentials)
    app = FastAPI(
        title="HushGuard AI Acoustic Engine",
        version="1.0.0",
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )

    def _svc() -> HushGuardAIService:
        return service if service is not None else get_default_service()

    def authenticate(authorization: str | None = Header(default=None)) -> str:
        if not authorization:
            raise HTTPException(
                status_code=401,
                detail="Bearer authentication required.",
                headers={"WWW-Authenticate": "Bearer"},
            )
        scheme, separator, token = authorization.partition(" ")
        if not separator or scheme.lower() != "bearer" or not token:
            raise HTTPException(
                status_code=401,
                detail="Bearer authentication required.",
                headers={"WWW-Authenticate": "Bearer"},
            )
        matched_owner: str | None = None
        for owner, expected in owner_tokens.items():
            if hmac.compare_digest(token, expected):
                matched_owner = owner
        if matched_owner is None:
            raise HTTPException(
                status_code=401,
                detail="Invalid bearer credential.",
                headers={"WWW-Authenticate": "Bearer"},
            )
        return matched_owner

    def validate_timestamp(timestamp: datetime | None) -> datetime:
        now = datetime.now(timezone.utc)
        if timestamp is not None:
            supplied = timestamp if timestamp.tzinfo else timestamp.replace(tzinfo=timezone.utc)
            if abs((supplied - now).total_seconds()) > MAX_TIMESTAMP_SKEW_SECONDS:
                raise HTTPException(
                    status_code=422,
                    detail="Timestamp is outside the permitted 30-second clock-skew window.",
                )
        return now

    def limited_analysis(call: Any) -> Any:
        try:
            return call()
        except SessionCapacityError as exc:
            raise HTTPException(status_code=429, detail="Active session limit reached.") from exc

    @app.get("/health")
    def health(_owner: str = Depends(authenticate)) -> dict[str, str]:
        svc = _svc()
        return {
            "status": "ok",
            "backend": svc.classifier.backend,
            "model_version": svc.classifier.model_version,
        }

    @app.post("/v1/analyze/waveform", response_model=AcousticAnalysisResponse)
    def analyze_waveform(
        req: WaveformAnalyzeRequest,
        owner: str = Depends(authenticate),
    ) -> AcousticAnalysisResponse:
        now = validate_timestamp(req.timestamp)
        arr = np.asarray(req.samples, dtype=np.float32)
        return limited_analysis(
            lambda: _svc().analyze_window(
                arr,
                sample_rate=req.sample_rate,
                session_id=req.session_id,
                timestamp=now,
                owner_id=owner,
            )
        )

    @app.post("/v1/analyze/audio-file", response_model=AcousticAnalysisResponse)
    async def analyze_audio_file(
        file: UploadFile = File(...),
        session_id: str = Form("default", min_length=1, max_length=128),
        owner: str = Depends(authenticate),
    ) -> AcousticAnalysisResponse:
        handle = file.file
        try:
            handle.seek(0, 2)
            upload_size = handle.tell()
            handle.seek(0)
            if upload_size == 0:
                raise HTTPException(status_code=422, detail="Uploaded audio file is empty.")
            if upload_size > max_audio_file_bytes:
                raise HTTPException(status_code=413, detail="Uploaded audio file exceeds the size limit.")
            try:
                info = sf.info(handle)
            except Exception as exc:
                raise HTTPException(status_code=415, detail="Unsupported audio file.") from exc
            if info.frames <= 0 or info.samplerate < 8000 or info.samplerate > 96000:
                raise HTTPException(status_code=422, detail="Audio metadata is outside supported limits.")
            if info.channels < 1 or info.channels > 2:
                raise HTTPException(status_code=422, detail="Audio must contain one or two channels.")
            duration = info.frames / info.samplerate
            if duration > max_audio_duration_seconds:
                raise HTTPException(status_code=413, detail="Decoded audio duration exceeds the limit.")
            handle.seek(0)
            try:
                data, sr = sf.read(handle, frames=info.frames, dtype="float32", always_2d=True)
            except Exception as exc:
                raise HTTPException(status_code=415, detail="Unsupported audio file.") from exc
            if len(data) != info.frames:
                raise HTTPException(status_code=422, detail="Audio file ended before its declared frame count.")
            mono = np.mean(data, axis=1, dtype=np.float32)
        finally:
            await file.close()

        return limited_analysis(
            lambda: _svc().analyze_window(
                mono,
                sample_rate=int(sr),
                session_id=session_id,
                owner_id=owner,
            )
        )

    @app.post("/v1/stream/chunk", response_model=list[AcousticAnalysisResponse])
    def analyze_stream_chunk(
        req: WaveformAnalyzeRequest,
        owner: str = Depends(authenticate),
    ) -> list[AcousticAnalysisResponse]:
        validate_timestamp(req.timestamp)
        arr = np.asarray(req.samples, dtype=np.float32)
        return limited_analysis(
            lambda: _svc().analyze_stream_chunk(
                arr,
                sample_rate=req.sample_rate,
                session_id=req.session_id,
                owner_id=owner,
            )
        )

    @app.post("/v1/stream/reset")
    def reset_stream(
        session_id: str = Query(default="default", min_length=1, max_length=128),
        owner: str = Depends(authenticate),
    ) -> dict[str, str]:
        if not _svc().reset_session(owner, session_id):
            raise HTTPException(status_code=404, detail="Session not found.")
        return {"status": "reset", "session_id": session_id}

    app.add_middleware(RequestBodyLimitMiddleware, max_bytes=max_request_body_bytes)
    return app
