"""Automated tests for streaming audio buffer and sliding-window inference."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import numpy as np

from hushguard_ai.audio.streaming import AudioStreamProcessor
from hushguard_ai.config import AI_ENGINE_ROOT, EngineConfig
from hushguard_ai.inference.classifier import AcousticClassifier
from hushguard_ai.risk.engine import RiskAssessmentEngine
from tests.conftest import make_harmonic_tone


def test_streaming_processor_window_and_hop_counts(engine_config: EngineConfig) -> None:
    t0 = datetime(2026, 12, 6, 10, 0, 0, tzinfo=timezone.utc)
    proc = AudioStreamProcessor(engine_config.audio, start_time=t0)

    # 3.5 seconds at 16 kHz -> windows at [0..2.0], [0.5..2.5], [1.0..3.0], [1.5..3.5] = 4 windows
    audio = make_harmonic_tone(duration_s=3.5, sr=16000, f0=220.0, amplitude=0.2)
    chunk_size = 4000  # 0.25s irregular chunks
    windows = []
    for start in range(0, len(audio), chunk_size):
        windows.extend(proc.push_chunk(audio[start : start + chunk_size], sample_rate=16000))

    assert len(windows) == 4
    assert windows[0].start_offset_seconds == 0.0
    assert windows[0].end_offset_seconds == 2.0
    assert windows[-1].start_offset_seconds == 1.5
    assert windows[-1].end_offset_seconds == 3.5
    assert all(len(w.waveform) == engine_config.audio.window_samples for w in windows)


def test_streaming_resamples_stereo_and_flushes_tail(engine_config: EngineConfig) -> None:
    proc = AudioStreamProcessor(engine_config.audio)
    # 1.0s of 48kHz stereo audio (< 2.0s window -> buffered until flush)
    sr_in = 48000
    mono = make_harmonic_tone(duration_s=1.0, sr=sr_in, f0=300.0, amplitude=0.2)
    stereo = np.stack([mono, mono], axis=-1)

    emitted = proc.push_chunk(stereo, sample_rate=sr_in)
    assert emitted == []

    flushed = proc.flush()
    assert len(flushed) == 1
    assert len(flushed[0].waveform) == engine_config.audio.window_samples


def test_end_to_end_streaming_with_onnx_and_risk_engine(engine_config: EngineConfig) -> None:
    onnx_path = AI_ENGINE_ROOT / "models" / "hushguard_cnn.onnx"
    assert onnx_path.exists(), "Trained ONNX model must exist before running streaming tests."

    classifier = AcousticClassifier(model_path=onnx_path, config=engine_config, backend="onnx")
    proc = AudioStreamProcessor(engine_config.audio)
    risk = RiskAssessmentEngine(engine_config)

    silence = np.zeros(int(3.0 * 16000), dtype=np.float32)
    assessments = []
    for start in range(0, len(silence), 8000):
        for win in proc.push_chunk(silence[start : start + 8000], sample_rate=16000):
            pred = classifier.predict_waveform(win.waveform, sample_rate=win.sample_rate)
            end = datetime.now(timezone.utc)
            assessments.append(
                risk.evaluate(
                    pred,
                    timestamp=end,
                    evidence_start=end - timedelta(seconds=2),
                    evidence_end=end,
                )
            )

    assert len(assessments) == 3
    for res in assessments:
        assert res.classification == "silence"
        assert res.should_alert is False
