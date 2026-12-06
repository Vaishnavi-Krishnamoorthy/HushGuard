"""Standalone FastAPI microservice exposing the HushGuard AI Acoustic Engine."""

from __future__ import annotations

import io
from datetime import datetime, timezone
from functools import lru_cache

import librosa
import numpy as np
import soundfile as sf
from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from pydantic import BaseModel, Field

from hushguard_ai.audio.streaming import AudioStreamProcessor
from hushguard_ai.config import EngineConfig
from hushguard_ai.inference.classifier import AcousticClassifier
from hushguard_ai.integration.schemas import AcousticAnalysisResponse
from hushguard_ai.risk.engine import RiskAssessmentEngine


class WaveformAnalyzeRequest(BaseModel):
    samples: list[float] = Field(min_length=160)
    sample_rate: int = Field(default=16000, ge=8000, le=96000)
    session_id: str = Field(default="default", min_length=1, max_length=128)
    timestamp: datetime | None = None


class SessionState:
    def __init__(self, config: EngineConfig) -> None:
        self.stream = AudioStreamProcessor(config.audio)
        self.risk = RiskAssessmentEngine(config)


class HushGuardAIService:
    """Orchestrates classifier, streaming buffer, and risk engine per session."""

    def __init__(
        self,
        classifier: AcousticClassifier | None = None,
        config: EngineConfig | None = None,
    ) -> None:
        self.config = config or EngineConfig.from_json()
        self.classifier = classifier or AcousticClassifier(config=self.config)
        self._sessions: dict[str, SessionState] = {}

    def get_session(self, session_id: str) -> SessionState:
        if session_id not in self._sessions:
            self._sessions[session_id] = SessionState(self.config)
        return self._sessions[session_id]

    def reset_session(self, session_id: str) -> None:
        if session_id in self._sessions:
            state = self._sessions[session_id]
            state.stream.reset()
            state.risk.reset()

    def analyze_window(
        self,
        waveform: np.ndarray,
        sample_rate: int,
        session_id: str = "default",
        timestamp: datetime | None = None,
    ) -> AcousticAnalysisResponse:
        state = self.get_session(session_id)
        pred = self.classifier.predict_waveform(waveform, sample_rate=sample_rate)
        assessment = state.risk.evaluate(pred, timestamp=timestamp or datetime.now(timezone.utc))
        return AcousticAnalysisResponse.from_assessment(assessment)

    def analyze_stream_chunk(
        self,
        chunk: np.ndarray,
        sample_rate: int,
        session_id: str = "default",
    ) -> list[AcousticAnalysisResponse]:
        state = self.get_session(session_id)
        windows = state.stream.push_chunk(chunk, sample_rate=sample_rate)
        results: list[AcousticAnalysisResponse] = []
        for win in windows:
            pred = self.classifier.predict_waveform(win.waveform, sample_rate=win.sample_rate)
            assessment = state.risk.evaluate(pred, timestamp=win.timestamp)
            results.append(AcousticAnalysisResponse.from_assessment(assessment))
        return results


@lru_cache(maxsize=1)
def get_default_service() -> HushGuardAIService:
    return HushGuardAIService()


def create_app(service: HushGuardAIService | None = None) -> FastAPI:
    app = FastAPI(title="HushGuard AI Acoustic Engine", version="1.0.0")

    def _svc() -> HushGuardAIService:
        return service if service is not None else get_default_service()

    @app.get("/health")
    def health() -> dict[str, str]:
        svc = _svc()
        return {
            "status": "ok",
            "backend": svc.classifier.backend,
            "model_version": svc.classifier.model_version,
        }

    @app.post("/v1/analyze/waveform", response_model=AcousticAnalysisResponse)
    def analyze_waveform(req: WaveformAnalyzeRequest) -> AcousticAnalysisResponse:
        arr = np.asarray(req.samples, dtype=np.float32)
        return _svc().analyze_window(
            arr,
            sample_rate=req.sample_rate,
            session_id=req.session_id,
            timestamp=req.timestamp,
        )

    @app.post("/v1/analyze/audio-file", response_model=AcousticAnalysisResponse)
    async def analyze_audio_file(
        file: UploadFile = File(...),
        session_id: str = Form("default"),
    ) -> AcousticAnalysisResponse:
        raw_bytes = await file.read()
        if not raw_bytes:
            raise HTTPException(status_code=422, detail="Uploaded audio file is empty.")
        try:
            data, sr = sf.read(io.BytesIO(raw_bytes), dtype="float32", always_2d=True)
            mono = np.mean(data, axis=1, dtype=np.float32)
        except Exception as exc:
            try:
                mono, sr = librosa.load(io.BytesIO(raw_bytes), sr=None, mono=True)
                mono = mono.astype(np.float32)
            except Exception as inner:
                raise HTTPException(status_code=415, detail=f"Unsupported audio file: {inner}") from exc
        return _svc().analyze_window(mono, sample_rate=int(sr), session_id=session_id)

    @app.post("/v1/stream/chunk", response_model=list[AcousticAnalysisResponse])
    def analyze_stream_chunk(req: WaveformAnalyzeRequest) -> list[AcousticAnalysisResponse]:
        arr = np.asarray(req.samples, dtype=np.float32)
        return _svc().analyze_stream_chunk(
            arr,
            sample_rate=req.sample_rate,
            session_id=req.session_id,
        )

    @app.post("/v1/stream/reset")
    def reset_stream(session_id: str = "default") -> dict[str, str]:
        _svc().reset_session(session_id)
        return {"status": "reset", "session_id": session_id}

    return app
