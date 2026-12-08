"""Training, validation, testing, and checkpointing pipeline for AcousticDistressCNN."""

from __future__ import annotations

import json
import random
from pathlib import Path
from typing import Any

import numpy as np
import torch
import torch.nn as nn
from sklearn.metrics import (
    accuracy_score,
    classification_report,
    confusion_matrix,
    f1_score,
)
from torch.utils.data import DataLoader, Dataset

from hushguard_ai.config import TARGET_CLASSES
from hushguard_ai.models.cnn import AcousticDistressCNN


class AcousticFeatureDataset(Dataset):
    """Dataset backed by preprocessed NPZ feature archives with optional SpecAugment."""

    def __init__(self, npz_path: Path, augment: bool = False) -> None:
        data = np.load(npz_path)
        self.mel = data["mel"].astype(np.float32)
        self.mfcc = data["mfcc"].astype(np.float32)
        self.labels = data["labels"].astype(np.int64)
        self.augment = augment

    def __len__(self) -> int:
        return len(self.labels)

    def __getitem__(self, idx: int) -> tuple[torch.Tensor, torch.Tensor, torch.Tensor]:
        mel = self.mel[idx].copy()
        mfcc = self.mfcc[idx].copy()
        label = int(self.labels[idx])

        if self.augment:
            # Time & frequency masking (SpecAugment) for regularization
            _, n_mels, n_frames = mel.shape
            if random.random() < 0.6:
                f_width = random.randint(2, max(2, n_mels // 8))
                f0 = random.randint(0, max(0, n_mels - f_width))
                mel[:, f0 : f0 + f_width, :] = 0.0
            if random.random() < 0.6:
                t_width = random.randint(4, max(4, n_frames // 8))
                t0 = random.randint(0, max(0, n_frames - t_width))
                mel[:, :, t0 : t0 + t_width] = 0.0
                mfcc[:, :, t0 : t0 + t_width] = 0.0
            if random.random() < 0.4:
                noise_scale = random.uniform(0.01, 0.06)
                mel += np.random.normal(0.0, noise_scale, size=mel.shape).astype(np.float32)
                mfcc += np.random.normal(0.0, noise_scale * 0.5, size=mfcc.shape).astype(np.float32)

        return (
            torch.from_numpy(mel),
            torch.from_numpy(mfcc),
            torch.tensor(label, dtype=torch.long),
        )


def _seed_everything(seed: int) -> None:
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)
    if torch.cuda.is_available():
        torch.cuda.manual_seed_all(seed)


@torch.no_grad()
def evaluate_loader(
    model: nn.Module,
    loader: DataLoader,
    criterion: nn.Module,
    device: torch.device,
    class_names: tuple[str, ...] = TARGET_CLASSES,
) -> dict[str, Any]:
    model.eval()
    total_loss = 0.0
    total_samples = 0
    all_preds: list[int] = []
    all_targets: list[int] = []

    for mel, mfcc, y in loader:
        mel = mel.to(device, non_blocking=True)
        mfcc = mfcc.to(device, non_blocking=True)
        y = y.to(device, non_blocking=True)
        logits = model(mel, mfcc)
        loss = criterion(logits, y)
        bs = y.size(0)
        total_loss += float(loss.item()) * bs
        total_samples += bs
        preds = torch.argmax(logits, dim=1)
        all_preds.extend(preds.cpu().tolist())
        all_targets.extend(y.cpu().tolist())

    labels_idx = list(range(len(class_names)))
    acc = float(accuracy_score(all_targets, all_preds))
    macro_f1 = float(f1_score(all_targets, all_preds, labels=labels_idx, average="macro", zero_division=0))
    weighted_f1 = float(f1_score(all_targets, all_preds, labels=labels_idx, average="weighted", zero_division=0))
    report = classification_report(
        all_targets,
        all_preds,
        labels=labels_idx,
        target_names=list(class_names),
        output_dict=True,
        zero_division=0,
    )
    cm = confusion_matrix(all_targets, all_preds, labels=labels_idx).tolist()

    return {
        "loss": total_loss / max(total_samples, 1),
        "samples": total_samples,
        "accuracy": acc,
        "macro_f1": macro_f1,
        "weighted_f1": weighted_f1,
        "per_class": {cls: report[cls] for cls in class_names},
        "confusion_matrix": cm,
    }


def train_and_evaluate(
    processed_dir: Path,
    models_dir: Path,
    *,
    model_version: str = "1.0.0",
    epochs: int = 45,
    batch_size: int = 48,
    learning_rate: float = 1.5e-3,
    weight_decay: float = 2e-4,
    patience: int = 10,
    seed: int = 42,
) -> dict[str, Any]:
    """Train AcousticDistressCNN on real dataset features, checkpoint best model, and evaluate."""
    _seed_everything(seed)
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")

    train_ds = AcousticFeatureDataset(processed_dir / "train_features.npz", augment=True)
    val_ds = AcousticFeatureDataset(processed_dir / "val_features.npz", augment=False)
    test_ds = AcousticFeatureDataset(processed_dir / "test_features.npz", augment=False)

    train_loader = DataLoader(train_ds, batch_size=batch_size, shuffle=True, drop_last=False)
    val_loader = DataLoader(val_ds, batch_size=batch_size, shuffle=False)
    test_loader = DataLoader(test_ds, batch_size=batch_size, shuffle=False)

    # Inverse-sqrt class weights to prevent majority classes from dominating minority distress classes
    counts = np.bincount(train_ds.labels, minlength=len(TARGET_CLASSES)).astype(np.float32)
    counts = np.maximum(counts, 1.0)
    raw_weights = 1.0 / np.sqrt(counts)
    class_weights = torch.tensor(raw_weights / np.mean(raw_weights), dtype=torch.float32, device=device)

    criterion = nn.CrossEntropyLoss(weight=class_weights, label_smoothing=0.05)
    model = AcousticDistressCNN(num_classes=len(TARGET_CLASSES)).to(device)
    optimizer = torch.optim.AdamW(model.parameters(), lr=learning_rate, weight_decay=weight_decay)
    scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(optimizer, T_max=epochs, eta_min=1e-5)

    models_dir.mkdir(parents=True, exist_ok=True)
    ckpt_path = models_dir / "best_model.pt"

    best_val_f1 = -1.0
    best_epoch = 0
    epochs_no_improve = 0
    history: list[dict[str, float]] = []

    for epoch in range(1, epochs + 1):
        model.train()
        train_loss = 0.0
        train_correct = 0
        train_total = 0

        for mel, mfcc, y in train_loader:
            mel = mel.to(device, non_blocking=True)
            mfcc = mfcc.to(device, non_blocking=True)
            y = y.to(device, non_blocking=True)

            optimizer.zero_grad(set_to_none=True)
            logits = model(mel, mfcc)
            loss = criterion(logits, y)
            loss.backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), max_norm=2.0)
            optimizer.step()

            bs = y.size(0)
            train_loss += float(loss.item()) * bs
            train_correct += int((torch.argmax(logits, dim=1) == y).sum().item())
            train_total += bs

        scheduler.step()
        val_metrics = evaluate_loader(model, val_loader, criterion, device)
        train_acc = train_correct / max(train_total, 1)
        epoch_record = {
            "epoch": epoch,
            "train_loss": round(train_loss / max(train_total, 1), 4),
            "train_acc": round(train_acc, 4),
            "val_loss": round(val_metrics["loss"], 4),
            "val_acc": round(val_metrics["accuracy"], 4),
            "val_macro_f1": round(val_metrics["macro_f1"], 4),
        }
        history.append(epoch_record)
        print(
            f"Epoch {epoch:02d}/{epochs} | "
            f"train_loss={epoch_record['train_loss']:.4f} train_acc={epoch_record['train_acc']:.4f} | "
            f"val_loss={epoch_record['val_loss']:.4f} val_acc={epoch_record['val_acc']:.4f} "
            f"val_macro_f1={epoch_record['val_macro_f1']:.4f}"
        )

        if val_metrics["macro_f1"] > best_val_f1:
            best_val_f1 = val_metrics["macro_f1"]
            best_epoch = epoch
            epochs_no_improve = 0
            torch.save(
                {
                    "model_state_dict": model.state_dict(),
                    "model_version": model_version,
                    "classes": list(TARGET_CLASSES),
                    "epoch": epoch,
                    "val_macro_f1": best_val_f1,
                    "val_accuracy": val_metrics["accuracy"],
                    "mel_shape": list(train_ds.mel.shape[1:]),
                    "mfcc_shape": list(train_ds.mfcc.shape[1:]),
                },
                ckpt_path,
            )
        else:
            epochs_no_improve += 1
            if epochs_no_improve >= patience:
                print(f"Early stopping at epoch {epoch} (best epoch={best_epoch}, val_macro_f1={best_val_f1:.4f})")
                break

    # Load best checkpoint and evaluate on validation and held-out test splits
    best_ckpt = torch.load(ckpt_path, map_location=device, weights_only=True)
    model.load_state_dict(best_ckpt["model_state_dict"])
    final_val = evaluate_loader(model, val_loader, criterion, device)
    final_test = evaluate_loader(model, test_loader, criterion, device)

    metrics_payload = {
        "model_version": model_version,
        "device": str(device),
        "best_epoch": best_epoch,
        "num_parameters": int(sum(p.numel() for p in model.parameters())),
        "train_samples": len(train_ds),
        "val_samples": len(val_ds),
        "test_samples": len(test_ds),
        "classes": list(TARGET_CLASSES),
        "history": history,
        "validation": final_val,
        "test": final_test,
    }
    (models_dir / "training_metrics.json").write_text(
        json.dumps(metrics_payload, indent=2), encoding="utf-8"
    )
    (models_dir / "labels.json").write_text(
        json.dumps({"classes": list(TARGET_CLASSES), "model_version": model_version}, indent=2),
        encoding="utf-8",
    )
    return metrics_payload
