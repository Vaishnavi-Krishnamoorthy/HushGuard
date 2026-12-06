"""ONNX model export and PyTorch-vs-ONNX Runtime numerical parity verification."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np
import onnx
import onnxruntime as ort
import torch

from hushguard_ai.config import TARGET_CLASSES
from hushguard_ai.models.cnn import AcousticDistressCNN


def export_checkpoint_to_onnx(
    checkpoint_path: Path,
    onnx_path: Path,
    opset_version: int = 18,
) -> Path:
    """Export a trained PyTorch checkpoint to ONNX with dynamic batch size."""
    ckpt = torch.load(checkpoint_path, map_location="cpu", weights_only=True)
    classes = ckpt.get("classes", list(TARGET_CLASSES))
    mel_shape = tuple(ckpt.get("mel_shape", [1, 64, 126]))
    mfcc_shape = tuple(ckpt.get("mfcc_shape", [3, 40, 126]))

    model = AcousticDistressCNN(num_classes=len(classes))
    model.load_state_dict(ckpt["model_state_dict"])
    model.eval()

    dummy_mel = torch.randn(1, *mel_shape, dtype=torch.float32)
    dummy_mfcc = torch.randn(1, *mfcc_shape, dtype=torch.float32)

    onnx_path.parent.mkdir(parents=True, exist_ok=True)
    torch.onnx.export(
        model,
        (dummy_mel, dummy_mfcc),
        str(onnx_path),
        input_names=["mel_spec", "mfcc"],
        output_names=["logits"],
        dynamic_axes={
            "mel_spec": {0: "batch_size"},
            "mfcc": {0: "batch_size"},
            "logits": {0: "batch_size"},
        },
        opset_version=opset_version,
        do_constant_folding=True,
    )

    # Validate ONNX graph integrity
    onnx_model = onnx.load(str(onnx_path))
    onnx.checker.check_model(onnx_model)
    return onnx_path


def verify_onnx_parity(
    checkpoint_path: Path,
    onnx_path: Path,
    test_npz_path: Path | None = None,
    max_samples: int = 64,
) -> dict[str, Any]:
    """Compare PyTorch vs ONNX Runtime outputs on real test samples (or random if test_npz omitted)."""
    ckpt = torch.load(checkpoint_path, map_location="cpu", weights_only=True)
    classes = ckpt.get("classes", list(TARGET_CLASSES))
    mel_shape = tuple(ckpt.get("mel_shape", [1, 64, 126]))
    mfcc_shape = tuple(ckpt.get("mfcc_shape", [3, 40, 126]))

    model = AcousticDistressCNN(num_classes=len(classes))
    model.load_state_dict(ckpt["model_state_dict"])
    model.eval()

    if test_npz_path and test_npz_path.exists():
        data = np.load(test_npz_path)
        mel_np = data["mel"][:max_samples].astype(np.float32)
        mfcc_np = data["mfcc"][:max_samples].astype(np.float32)
    else:
        rng = np.random.default_rng(0)
        mel_np = rng.standard_normal((8, *mel_shape), dtype=np.float32)
        mfcc_np = rng.standard_normal((8, *mfcc_shape), dtype=np.float32)

    with torch.no_grad():
        pt_logits = model(torch.from_numpy(mel_np), torch.from_numpy(mfcc_np)).numpy()

    session = ort.InferenceSession(str(onnx_path), providers=["CPUExecutionProvider"])
    ort_logits = session.run(
        ["logits"],
        {"mel_spec": mel_np, "mfcc": mfcc_np},
    )[0]

    max_abs_diff = float(np.max(np.abs(pt_logits - ort_logits)))
    pred_agreement = float(np.mean(np.argmax(pt_logits, axis=1) == np.argmax(ort_logits, axis=1)))
    report = {
        "samples_checked": int(len(mel_np)),
        "max_abs_logit_diff": max_abs_diff,
        "top1_agreement": pred_agreement,
        "onnx_file_bytes": int(onnx_path.stat().st_size),
    }
    (onnx_path.parent / "onnx_verification.json").write_text(
        json.dumps(report, indent=2), encoding="utf-8"
    )
    return report
