"""Unified ONNX Runtime (primary) and PyTorch acoustic distress classifier."""

from __future__ import annotations

import hashlib
import hmac
import json
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import onnxruntime as ort

from hushguard_ai.audio.features import AcousticFeatures, extract_features
from hushguard_ai.audio.preprocessing import PreprocessedAudio, load_audio, preprocess_audio
from hushguard_ai.audio.vad import VadResult, detect_voice_activity
from hushguard_ai.config import AI_ENGINE_ROOT, TARGET_CLASSES, EngineConfig


def _softmax(logits: np.ndarray) -> np.ndarray:
    shifted = logits - np.max(logits, axis=-1, keepdims=True)
    exp = np.exp(shifted)
    return (exp / np.sum(exp, axis=-1, keepdims=True)).astype(np.float32)


def validate_model_class_order(classes: object, source: str) -> tuple[str, ...]:
    """Reject missing, extra, or reordered labels before model output is exposed."""
    if not isinstance(classes, (list, tuple)) or tuple(classes) != TARGET_CLASSES:
        raise ValueError(f"{source} class labels must exactly match the 13-class HushGuard order.")
    return tuple(classes)


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _validate_onnx_signature(session: ort.InferenceSession) -> None:
    inputs = {item.name: item.shape for item in session.get_inputs()}
    outputs = {item.name: item.shape for item in session.get_outputs()}
    expected_inputs = {
        "mel_spec": (1, 64, 126),
        "mfcc": (3, 40, 126),
    }
    if set(inputs) != set(expected_inputs):
        raise ValueError("ONNX model inputs do not match the expected feature contract.")
    for name, expected_tail in expected_inputs.items():
        shape = inputs[name]
        if (
            len(shape) != 4
            or tuple(shape[1:]) != expected_tail
            or shape[0] not in (None, "batch_size")
        ):
            raise ValueError(f"ONNX input {name!r} has an unexpected shape.")
    if set(outputs) != {"logits"}:
        raise ValueError("ONNX model must expose exactly one 'logits' output.")
    output_shape = outputs["logits"]
    if len(output_shape) != 2 or output_shape[1] != len(TARGET_CLASSES):
        raise ValueError("ONNX output dimension does not match the 13 ordered labels.")
    if output_shape[0] not in (None, "batch_size"):
        raise ValueError("ONNX output batch dimension must be dynamic.")


@dataclass(slots=True)
class ClassificationOutput:
    """Single-window acoustic classification and signal metadata."""

    classification: str
    confidence: float
    probabilities: dict[str, float]
    vad: VadResult
    features: AcousticFeatures
    preprocessed: PreprocessedAudio
    backend: str
    model_version: str


class AcousticClassifier:
    """Runs acoustic distress classification using ONNX Runtime or PyTorch checkpoint."""

    def __init__(
        self,
        model_path: Path | str | None = None,
        config: EngineConfig | None = None,
        backend: str = "auto",
    ) -> None:
        self.config = config or EngineConfig.from_json()
        models_dir = AI_ENGINE_ROOT / "models"
        onnx_default = models_dir / "hushguard_cnn.onnx"
        pt_default = models_dir / "best_model.pt"

        if model_path is not None:
            resolved = Path(model_path)
            if backend == "auto":
                backend = "onnx" if resolved.suffix.lower() == ".onnx" else "pytorch"
        elif backend == "onnx" or (backend == "auto" and onnx_default.exists()):
            resolved = onnx_default
            backend = "onnx"
        else:
            resolved = pt_default
            backend = "pytorch"

        self.model_path = resolved
        self.backend = backend
        self.classes: tuple[str, ...] = self.config.classes
        self.model_version: str = self.config.model_version

        labels_file = resolved.parent / "labels.json"
        manifest_file = resolved.parent / "model_manifest.json"
        if not labels_file.is_file() or not manifest_file.is_file():
            raise ValueError("Model labels and integrity manifest are required.")
        labels_meta = json.loads(labels_file.read_text(encoding="utf-8"))
        manifest = json.loads(manifest_file.read_text(encoding="utf-8"))
        self.classes = validate_model_class_order(labels_meta.get("classes"), "labels.json")
        manifest_classes = validate_model_class_order(manifest.get("classes"), "model manifest")
        if self.classes != manifest_classes:
            raise ValueError("Model manifest labels do not match labels.json.")
        self.model_version = str(labels_meta.get("model_version", ""))
        if not self.model_version or self.model_version != str(manifest.get("model_version", "")):
            raise ValueError("Model version does not match the integrity manifest.")

        artifact = manifest.get("artifacts", {}).get(resolved.name)
        if not isinstance(artifact, dict) or not resolved.is_file():
            raise ValueError("Model file is not listed in the integrity manifest.")
        actual_hash = _sha256_file(resolved)
        if not hmac.compare_digest(actual_hash, str(artifact.get("sha256", ""))):
            raise ValueError("Model file SHA-256 does not match the integrity manifest.")

        self._ort_session: ort.InferenceSession | None = None
        self._pt_model: object | None = None

        if self.backend == "onnx":
            self._ort_session = ort.InferenceSession(
                str(self.model_path), providers=["CPUExecutionProvider"]
            )
            _validate_onnx_signature(self._ort_session)
        elif self.backend == "pytorch":
            import torch
            from hushguard_ai.models.cnn import AcousticDistressCNN

            ckpt = torch.load(self.model_path, map_location="cpu", weights_only=True)
            self.classes = validate_model_class_order(ckpt.get("classes"), "PyTorch checkpoint")
            self.model_version = str(ckpt.get("model_version", ""))
            if self.model_version != str(manifest.get("model_version", "")):
                raise ValueError("PyTorch checkpoint version does not match the integrity manifest.")
            model = AcousticDistressCNN(num_classes=len(self.classes))
            model.load_state_dict(ckpt["model_state_dict"])
            model.eval()
            self._pt_model = model
        else:
            raise ValueError(f"Unsupported inference backend: {self.backend}")

    def predict_features(self, mel: np.ndarray, mfcc: np.ndarray) -> np.ndarray:
        """Run forward pass on pre-extracted (1,64,T) and (3,40,T) tensors; returns probabilities."""
        mel_b = mel[np.newaxis, ...].astype(np.float32) if mel.ndim == 3 else mel.astype(np.float32)
        mfcc_b = (
            mfcc[np.newaxis, ...].astype(np.float32) if mfcc.ndim == 3 else mfcc.astype(np.float32)
        )

        if self._ort_session is not None:
            logits = self._ort_session.run(
                ["logits"], {"mel_spec": mel_b, "mfcc": mfcc_b}
            )[0]
        elif self._pt_model is not None:
            import torch

            with torch.no_grad():
                logits = (
                    self._pt_model(torch.from_numpy(mel_b), torch.from_numpy(mfcc_b))  # type: ignore[operator]
                    .cpu()
                    .numpy()
                )
        else:
            raise RuntimeError("Classifier model is not initialized.")

        return _softmax(logits)[0]

    def predict_waveform(
        self,
        waveform: np.ndarray,
        sample_rate: int = 16000,
    ) -> ClassificationOutput:
        """Preprocess, compute VAD & features, and classify an audio waveform window."""
        prep = preprocess_audio(waveform, sample_rate, self.config.audio)
        vad = detect_voice_activity(prep.raw_waveform, self.config.audio.sample_rate, self.config.vad)
        feats = extract_features(prep, self.config.audio)
        probs_arr = self.predict_features(feats.mel_spectrogram, feats.mfcc_stack)

        # If physical signal is pure silence (< threshold and no VAD activity), enforce acoustic sanity
        probs = {cls: float(probs_arr[i]) for i, cls in enumerate(self.classes)}
        if prep.is_near_silent and not vad.has_activity:
            # Blend with silence observation when waveform RMS is truly below sensor noise floor
            sil_prob = max(probs.get("silence", 0.0), 0.90)
            remainder = max(0.0, 1.0 - sil_prob)
            non_sil_sum = sum(v for k, v in probs.items() if k != "silence")
            for k in probs:
                if k == "silence":
                    probs[k] = sil_prob
                else:
                    probs[k] = (probs[k] / max(non_sil_sum, 1e-8)) * remainder

        best_cls = max(probs, key=lambda k: probs[k])
        best_conf = float(probs[best_cls])

        return ClassificationOutput(
            classification=best_cls,
            confidence=best_conf,
            probabilities=probs,
            vad=vad,
            features=feats,
            preprocessed=prep,
            backend=self.backend,
            model_version=self.model_version,
        )

    def predict_file(self, audio_path: Path | str) -> ClassificationOutput:
        """Load an audio file from disk and classify its primary window."""
        wav, sr = load_audio(audio_path, target_sr=self.config.audio.sample_rate)
        return self.predict_waveform(wav, sample_rate=sr)
