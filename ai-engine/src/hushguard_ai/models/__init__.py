"""PyTorch CNN model, training pipeline, and ONNX export."""

from hushguard_ai.models.cnn import AcousticDistressCNN
from hushguard_ai.models.export_onnx import export_checkpoint_to_onnx, verify_onnx_parity
from hushguard_ai.models.train import train_and_evaluate

__all__ = [
    "AcousticDistressCNN",
    "export_checkpoint_to_onnx",
    "train_and_evaluate",
    "verify_onnx_parity",
]
