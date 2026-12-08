"""Guard the shared class-index contract across model and inference metadata."""

from __future__ import annotations

import json

import torch

from hushguard_ai.config import AI_ENGINE_ROOT, TARGET_CLASSES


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
