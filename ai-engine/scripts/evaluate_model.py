"""CLI tool to run held-out test evaluation on PyTorch checkpoint and ONNX model."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import torch
import torch.nn as nn
from torch.utils.data import DataLoader

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from hushguard_ai.config import AI_ENGINE_ROOT, TARGET_CLASSES
from hushguard_ai.inference.classifier import AcousticClassifier
from hushguard_ai.models.cnn import AcousticDistressCNN
from hushguard_ai.models.export_onnx import verify_onnx_parity
from hushguard_ai.models.train import AcousticFeatureDataset, evaluate_loader


def main() -> None:
    processed_dir = AI_ENGINE_ROOT / "data" / "processed"
    models_dir = AI_ENGINE_ROOT / "models"
    ckpt_path = models_dir / "best_model.pt"
    onnx_path = models_dir / "hushguard_cnn.onnx"
    test_npz = processed_dir / "test_features.npz"

    ckpt = torch.load(ckpt_path, map_location="cpu", weights_only=True)
    model = AcousticDistressCNN(num_classes=len(TARGET_CLASSES))
    model.load_state_dict(ckpt["model_state_dict"])
    test_ds = AcousticFeatureDataset(test_npz, augment=False)
    test_loader = DataLoader(test_ds, batch_size=64, shuffle=False)
    pt_metrics = evaluate_loader(model, test_loader, nn.CrossEntropyLoss(), torch.device("cpu"))

    onnx_clf = AcousticClassifier(model_path=onnx_path, backend="onnx")
    data = np.load(test_npz)
    mel = data["mel"]
    mfcc = data["mfcc"]
    labels = data["labels"]
    onnx_preds = [int(np.argmax(onnx_clf.predict_features(mel[i], mfcc[i]))) for i in range(len(labels))]
    onnx_acc = float(np.mean(np.array(onnx_preds) == labels))

    parity = verify_onnx_parity(ckpt_path, onnx_path, test_npz, max_samples=min(256, len(labels)))
    summary = {
        "pytorch_test_accuracy": round(pt_metrics["accuracy"], 4),
        "pytorch_test_macro_f1": round(pt_metrics["macro_f1"], 4),
        "pytorch_test_weighted_f1": round(pt_metrics["weighted_f1"], 4),
        "onnx_test_accuracy": round(onnx_acc, 4),
        "onnx_parity": parity,
    }
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
