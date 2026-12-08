"""Shared pytest fixtures for HushGuard AI Acoustic Engine tests."""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pytest

AI_ENGINE_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = AI_ENGINE_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from hushguard_ai.audio.features import AcousticFeatures
from hushguard_ai.audio.preprocessing import PreprocessedAudio
from hushguard_ai.audio.vad import VadResult
from hushguard_ai.config import TARGET_CLASSES, EngineConfig
from hushguard_ai.inference.classifier import ClassificationOutput


@pytest.fixture(scope="session")
def engine_config() -> EngineConfig:
    return EngineConfig.from_json()


@pytest.fixture(scope="session")
def sample_rate(engine_config: EngineConfig) -> int:
    return engine_config.audio.sample_rate


def make_harmonic_tone(
    duration_s: float = 2.0,
    sr: int = 16000,
    f0: float = 220.0,
    amplitude: float = 0.25,
) -> np.ndarray:
    t = np.linspace(0.0, duration_s, int(sr * duration_s), endpoint=False, dtype=np.float32)
    sig = (
        0.6 * np.sin(2.0 * np.pi * f0 * t)
        + 0.3 * np.sin(2.0 * np.pi * 2.0 * f0 * t)
        + 0.1 * np.sin(2.0 * np.pi * 3.0 * f0 * t)
    )
    return (amplitude * sig).astype(np.float32)


def make_classification_output(
    classification: str,
    confidence: float,
    *,
    raw_rms: float = 0.08,
    noise_floor_rms: float = 0.01,
    has_activity: bool = True,
    is_near_silent: bool = False,
) -> ClassificationOutput:
    """Build a ClassificationOutput for deterministic risk-engine testing."""
    probs = {cls: 0.005 for cls in TARGET_CLASSES}
    probs[classification] = confidence
    total = sum(probs.values())
    probs = {k: v / total for k, v in probs.items()}

    raw_dbfs = float(20.0 * np.log10(max(raw_rms, 1e-8)))
    dummy = np.zeros(1600, dtype=np.float32)
    return ClassificationOutput(
        classification=classification,
        confidence=confidence,
        probabilities=probs,
        vad=VadResult(
            has_activity=has_activity,
            has_voice_like_activity=has_activity and classification in {
                "normal_speech", "whispering", "shouting", "screaming", "crying", "agitated_speech", "laughing"
            },
            active_frame_ratio=0.6 if has_activity else 0.0,
            voiced_frame_ratio=0.5 if has_activity else 0.0,
            mean_frame_db=raw_dbfs,
            peak_frame_db=raw_dbfs + 3.0,
            transient_crest_factor=4.0,
        ),
        features=AcousticFeatures(
            mel_spectrogram=np.zeros((1, 64, 126), dtype=np.float32),
            mfcc_stack=np.zeros((3, 40, 126), dtype=np.float32),
            spectral_centroid_hz=1200.0,
            spectral_rolloff_hz=2800.0,
            zero_crossing_rate=0.08,
            crest_factor=4.0,
            raw_dbfs=raw_dbfs,
            is_near_silent=is_near_silent,
        ),
        preprocessed=PreprocessedAudio(
            waveform=dummy,
            raw_waveform=dummy,
            sample_rate=16000,
            raw_rms=raw_rms,
            raw_dbfs=raw_dbfs,
            peak_amplitude=min(1.0, raw_rms * 2.5),
            estimated_noise_floor_rms=noise_floor_rms,
            is_near_silent=is_near_silent,
        ),
        backend="onnx",
        model_version="1.0.0",
    )
