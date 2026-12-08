"""CLI script to train AcousticDistressCNN, evaluate on test set, and export ONNX."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from hushguard_ai.config import AI_ENGINE_ROOT, EngineConfig
from hushguard_ai.models.export_onnx import export_checkpoint_to_onnx, verify_onnx_parity
from hushguard_ai.models.train import train_and_evaluate


def main() -> None:
    parser = argparse.ArgumentParser(description="Train HushGuard Acoustic CNN and export ONNX")
    parser.add_argument("--epochs", type=int, default=45)
    parser.add_argument("--batch-size", type=int, default=48)
    parser.add_argument("--lr", type=float, default=1.5e-3)
    parser.add_argument("--patience", type=int, default=10)
    args = parser.parse_args()

    cfg = EngineConfig.from_json()
    processed_dir = AI_ENGINE_ROOT / "data" / "processed"
    models_dir = AI_ENGINE_ROOT / "models"

    metrics = train_and_evaluate(
        processed_dir=processed_dir,
        models_dir=models_dir,
        model_version=cfg.model_version,
        epochs=args.epochs,
        batch_size=args.batch_size,
        learning_rate=args.lr,
        patience=args.patience,
    )
    print("\n=== Held-out Test Summary ===")
    print(f"Test Accuracy:   {metrics['test']['accuracy']:.4f}")
    print(f"Test Macro-F1:   {metrics['test']['macro_f1']:.4f}")
    print(f"Test Weighted-F1:{metrics['test']['weighted_f1']:.4f}")

    ckpt_path = models_dir / "best_model.pt"
    onnx_path = models_dir / "hushguard_cnn.onnx"
    export_checkpoint_to_onnx(ckpt_path, onnx_path)
    parity = verify_onnx_parity(ckpt_path, onnx_path, processed_dir / "test_features.npz")
    print("\n=== ONNX Export Verification ===")
    print(json.dumps(parity, indent=2))


if __name__ == "__main__":
    main()
