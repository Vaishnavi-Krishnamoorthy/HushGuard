"""Automated tests for PyTorch model checkpoint loading, inference, and real test metrics."""

from __future__ import annotations

import json
import math

import numpy as np

from hushguard_ai.config import AI_ENGINE_ROOT, TARGET_CLASSES, EngineConfig
from hushguard_ai.inference.classifier import AcousticClassifier
from tests.conftest import make_harmonic_tone


def test_pytorch_classifier_loads_and_predicts_all_classes(engine_config: EngineConfig) -> None:
    ckpt_path = AI_ENGINE_ROOT / "models" / "best_model.pt"
    assert ckpt_path.exists(), "PyTorch checkpoint best_model.pt must exist."

    clf = AcousticClassifier(model_path=ckpt_path, config=engine_config, backend="pytorch")
    tone = make_harmonic_tone(duration_s=2.0, sr=16000, f0=260.0, amplitude=0.2)
    out = clf.predict_waveform(tone, sample_rate=16000)

    assert out.backend == "pytorch"
    assert out.classification in TARGET_CLASSES
    assert set(out.probabilities.keys()) == set(TARGET_CLASSES)
    assert math.isclose(sum(out.probabilities.values()), 1.0, rel_tol=1e-4, abs_tol=1e-4)
    assert 0.0 <= out.confidence <= 1.0


def test_real_test_split_inference_matches_recorded_metrics(engine_config: EngineConfig) -> None:
    ckpt_path = AI_ENGINE_ROOT / "models" / "best_model.pt"
    test_npz = AI_ENGINE_ROOT / "data" / "processed" / "test_features.npz"
    metrics_json = AI_ENGINE_ROOT / "models" / "training_metrics.json"
    assert ckpt_path.exists() and test_npz.exists() and metrics_json.exists()

    clf = AcousticClassifier(model_path=ckpt_path, config=engine_config, backend="pytorch")
    data = np.load(test_npz)
    mel = data["mel"]
    mfcc = data["mfcc"]
    labels = data["labels"]

    correct = 0
    for i in range(len(labels)):
        probs = clf.predict_features(mel[i], mfcc[i])
        if int(np.argmax(probs)) == int(labels[i]):
            correct += 1
    actual_acc = correct / len(labels)

    recorded = json.loads(metrics_json.read_text(encoding="utf-8"))
    assert abs(actual_acc - recorded["test"]["accuracy"]) < 1e-4
    assert actual_acc > 0.45
