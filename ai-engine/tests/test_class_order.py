"""Guard the shared class-index contract across model and inference metadata."""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest
import torch

from hushguard_ai.config import AI_ENGINE_ROOT, TARGET_CLASSES
from hushguard_ai.inference.classifier import _validate_onnx_signature, validate_model_class_order


def test_all_model_artifacts_preserve_the_13_class_order() -> None:
    labels = json.loads((AI_ENGINE_ROOT / "models" / "labels.json").read_text(encoding="utf-8"))
    metrics = json.loads(
        (AI_ENGINE_ROOT / "models" / "training_metrics.json").read_text(encoding="utf-8")
    )
    checkpoint = torch.load(
        AI_ENGINE_ROOT / "models" / "best_model.pt",
        map_location="cpu",
        weights_only=True,
    )

    expected = list(TARGET_CLASSES)
    assert len(expected) == 13
    assert labels["classes"] == expected
    assert metrics["classes"] == expected
    assert checkpoint["classes"] == expected


@pytest.mark.parametrize(
    "classes",
    [
        list(TARGET_CLASSES[:-1]),
        ["screaming", *TARGET_CLASSES[1:]],
        [*TARGET_CLASSES, "extra_class"],
    ],
)
def test_model_startup_validation_rejects_wrong_label_count_or_order(classes: list[str]) -> None:
    with pytest.raises(ValueError, match="13-class HushGuard order"):
        validate_model_class_order(classes, "test fixture")


def test_model_startup_validation_rejects_wrong_onnx_output_dimension() -> None:
    session = SimpleNamespace(
        get_inputs=lambda: [
            SimpleNamespace(name="mel_spec", shape=["batch_size", 1, 64, 126]),
            SimpleNamespace(name="mfcc", shape=["batch_size", 3, 40, 126]),
        ],
        get_outputs=lambda: [SimpleNamespace(name="logits", shape=["batch_size", 12])],
    )
    with pytest.raises(ValueError, match="13 ordered labels"):
        _validate_onnx_signature(session)
