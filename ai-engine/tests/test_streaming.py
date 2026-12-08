"""Automated tests for streaming audio buffer and sliding-window inference."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import numpy as np
import pytest

from hushguard_ai.audio.streaming import AudioStreamProcessor
from hushguard_ai.config import AI_ENGINE_ROOT, EngineConfig
from hushguard_ai.inference.classifier import AcousticClassifier
from hushguard_ai.risk.engine import RiskAssessmentEngine
from tests.conftest import make_classification_output, make_harmonic_tone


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


@pytest.mark.parametrize("event", ["screaming", "sharp_impacts", "glass_breaking"])
def test_streaming_continuous_event_windows_share_one_episode(
    engine_config: EngineConfig,
    event: str,
) -> None:
    sr = engine_config.audio.sample_rate
    start = datetime.now(timezone.utc) - timedelta(seconds=4)
    processor = AudioStreamProcessor(engine_config.audio, start_time=start)
    risk = RiskAssessmentEngine(engine_config)
    audio = np.full(4 * sr, 0.2, dtype=np.float32)
    windows = processor.push_chunk(audio, sample_rate=sr)

    assessments = []
    for window in windows:
        end = start + timedelta(seconds=window.end_offset_seconds)
        assessments.append(
            risk.evaluate(
                make_classification_output(event, 0.97),
                timestamp=end,
                evidence_start=start + timedelta(seconds=window.start_offset_seconds),
                evidence_end=end,
            )
        )

    assert len(windows) == 5
    assert all(result.should_alert is False for result in assessments)
    assert len(risk._independent_distress_events(list(risk._history))) == 1


def test_streaming_quiet_boundary_allows_a_new_distress_episode(
    engine_config: EngineConfig,
) -> None:
    sr = engine_config.audio.sample_rate
    duration = 6
    start = datetime.now(timezone.utc) - timedelta(seconds=duration)
    processor = AudioStreamProcessor(engine_config.audio, start_time=start)
    risk = RiskAssessmentEngine(engine_config)
    event = np.full(2 * sr, 0.2, dtype=np.float32)
    quiet = np.zeros(2 * sr, dtype=np.float32)
    audio = np.concatenate([event, quiet, event])

    windows = []
    for offset in range(0, len(audio), sr):
        windows.extend(processor.push_chunk(audio[offset : offset + sr], sample_rate=sr))

    assessments = []
    for window in windows:
        end = start + timedelta(seconds=window.end_offset_seconds)
        window_rms = float(np.sqrt(np.mean(np.square(window.waveform))))
        if window_rms < 1e-6:
            prediction = make_classification_output(
                "silence", 0.98, raw_rms=0.001, has_activity=False, is_near_silent=True
            )
        else:
            prediction = make_classification_output("screaming", 0.97)
        assessments.append(
            risk.evaluate(
                prediction,
                timestamp=end,
                evidence_start=start + timedelta(seconds=window.start_offset_seconds),
                evidence_end=end,
            )
        )

    assert len(windows) == 9
    assert any(result.should_alert for result in assessments)
    assert len(risk._independent_distress_events(list(risk._history))) == 2
