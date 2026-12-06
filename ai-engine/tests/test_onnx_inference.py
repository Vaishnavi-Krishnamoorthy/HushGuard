"""Automated tests for ONNX Runtime inference and PyTorch parity."""

from __future__ import annotations

import math

import numpy as np

from hushguard_ai.config import AI_ENGINE_ROOT, TARGET_CLASSES, EngineConfig
from hushguard_ai.inference.classifier import AcousticClassifier
from hushguard_ai.models.export_onnx import verify_onnx_parity
from tests.conftest import make_harmonic_tone


def test_onnx_classifier_runs_and_returns_valid_distribution(engine_config: EngineConfig) -> None:
    onnx_path = AI_ENGINE_ROOT / "models" / "hushguard_cnn.onnx"
    assert onnx_path.exists(), "ONNX model hushguard_cnn.onnx must exist."

    clf = AcousticClassifier(model_path=onnx_path, config=engine_config, backend="onnx")
    out = clf.predict_waveform(make_harmonic_tone(), sample_rate=16000)

    assert out.backend == "onnx"
    assert out.classification in TARGET_CLASSES
    assert math.isclose(sum(out.probabilities.values()), 1.0, rel_tol=1e-4, abs_tol=1e-4)

    silence_out = clf.predict_waveform(np.zeros(32000, dtype=np.float32), sample_rate=16000)
    assert silence_out.classification == "silence"
    assert silence_out.confidence >= 0.90


def test_onnx_matches_pytorch_on_real_test_samples() -> None:
    ckpt_path = AI_ENGINE_ROOT / "models" / "best_model.pt"
    onnx_path = AI_ENGINE_ROOT / "models" / "hushguard_cnn.onnx"
    test_npz = AI_ENGINE_ROOT / "data" / "processed" / "test_features.npz"
    assert ckpt_path.exists() and onnx_path.exists() and test_npz.exists()

    report = verify_onnx_parity(ckpt_path, onnx_path, test_npz, max_samples=64)
    assert report["samples_checked"] > 0
    assert report["max_abs_logit_diff"] < 1e-3
    assert report["top1_agreement"] >= 0.99
