"""Build leakage-free fixed-window audio training/val/test manifests and cached features."""

from __future__ import annotations

import csv
import hashlib
import json
from collections import Counter
from pathlib import Path

import numpy as np
import soundfile as sf
from tqdm import tqdm

from hushguard_ai.audio.features import extract_features
from hushguard_ai.audio.preprocessing import load_audio, preprocess_audio
from hushguard_ai.config import TARGET_CLASSES, EngineConfig
from hushguard_ai.datasets.catalog import DATASET_REVISIONS, ESC50_CLASS_MAP, RAVDESS_EMOTION_MAP


def _extract_active_windows(
    waveform: np.ndarray,
    sr: int,
    window_samples: int,
    hop_samples: int,
    max_windows: int,
    *,
    is_silence_class: bool = False,
) -> list[np.ndarray]:
    """Select active (or quiet for silence) fixed-length windows from a recording."""
    if len(waveform) <= window_samples:
        rms = float(np.sqrt(np.mean(waveform**2))) if len(waveform) else 0.0
        if is_silence_class and rms > 0.004:
            return []
        if not is_silence_class and rms < 0.004:
            return []
        padded = np.zeros(window_samples, dtype=np.float32)
        padded[: len(waveform)] = waveform
        return [padded]

    candidates: list[tuple[float, int]] = []
    for start in range(0, len(waveform) - window_samples + 1, hop_samples):
        seg = waveform[start : start + window_samples]
        rms = float(np.sqrt(np.mean(seg**2)))
        candidates.append((rms, start))

    if not candidates:
        return []

    if is_silence_class:
        quiet = [(rms, s) for (rms, s) in candidates if rms <= 0.004]
        quiet.sort(key=lambda x: x[0])
        return [waveform[s : s + window_samples].copy() for (_, s) in quiet[:max_windows]]

    # Filter out near-silent slices so event clips don't yield silent training windows
    active = [(rms, s) for (rms, s) in candidates if rms >= 0.006]
    if not active:
        active = sorted(candidates, key=lambda x: x[0], reverse=True)[:1]
    else:
        # Sort by RMS descending to prefer peak event energy, deduplicate heavily overlapping ones
        active.sort(key=lambda x: x[0], reverse=True)

    chosen_starts: list[int] = []
    min_sep = max(window_samples // 2, hop_samples)
    for _, start in active:
        if all(abs(start - prev) >= min_sep for prev in chosen_starts):
            chosen_starts.append(start)
        if len(chosen_starts) >= max_windows:
            break

    return [waveform[s : s + window_samples].copy() for s in chosen_starts]


def _extract_ravdess_silence_segments(
    waveform: np.ndarray,
    sr: int,
    window_samples: int,
) -> list[np.ndarray]:
    """Extract genuine low-RMS studio room-tone silence from RAVDESS intros/outros."""
    frame = int(0.2 * sr)
    quiet_chunks: list[np.ndarray] = []
    for start in range(0, max(len(waveform) - frame + 1, 0), frame):
        seg = waveform[start : start + frame]
        rms = float(np.sqrt(np.mean(seg**2)))
        peak = float(np.max(np.abs(seg)))
        if rms <= 0.003 and peak <= 0.015:
            quiet_chunks.append(seg)

    if len(quiet_chunks) < 3:
        return []
    concat = np.concatenate(quiet_chunks).astype(np.float32)
    if len(concat) >= window_samples:
        return [concat[:window_samples]]
    # Tile genuine quiet room-tone frames from the same recording to reach window_samples
    repeats = int(np.ceil(window_samples / len(concat)))
    tiled = np.tile(concat, repeats)[:window_samples]
    return [tiled.astype(np.float32)]


def prepare_window_manifest(
    raw_dir: Path,
    processed_dir: Path,
    config: EngineConfig | None = None,
    seed: int = 42,
) -> dict[str, object]:
    """Process ESC-50, RAVDESS, and curated FSD50K into leakage-free train/val/test NPZ splits."""
    cfg = config or EngineConfig()
    sr = cfg.audio.sample_rate
    win_samples = cfg.audio.window_samples
    hop_samples = int(0.75 * sr)
    rng = np.random.default_rng(seed)

    records: list[dict[str, object]] = []

    # 1. ESC-50 (official 5-fold split)
    esc_revision_root = raw_dir / "esc50" / DATASET_REVISIONS["esc50"]
    esc_candidates = sorted(
        path
        for path in esc_revision_root.glob("ESC-50-*")
        if (path / "meta" / "esc50.csv").exists()
    )
    esc_root = esc_candidates[0] if esc_candidates else esc_revision_root / "ESC-50-master"
    esc_csv = esc_root / "meta" / "esc50.csv"
    if esc_csv.exists():
        with open(esc_csv, "r", encoding="utf-8") as fh:
            for row in csv.DictReader(fh):
                cat = row["category"].strip()
                if cat not in ESC50_CLASS_MAP:
                    continue
                target_cls = ESC50_CLASS_MAP[cat]
                fold = int(row["fold"])
                split = "train" if fold <= 3 else ("val" if fold == 4 else "test")
                wav_path = esc_root / "audio" / row["filename"].strip()
                if wav_path.exists():
                    records.append(
                        {
                            "source": "esc50",
                            "split": split,
                            "label": target_cls,
                            "path": wav_path,
                            "clip_id": f"esc50_{row['filename']}",
                            "max_windows": 2,
                        }
                    )

    # 2. RAVDESS (strict actor-disjoint split + real studio room-tone silence)
    ravdess_root = raw_dir / "ravdess" / DATASET_REVISIONS["ravdess_speech_mirror"]
    ravdess_wavs = sorted(ravdess_root.rglob("*.wav"))
    silence_candidates: list[tuple[str, Path, int]] = []
    for wav_path in ravdess_wavs:
        parts = wav_path.stem.split("-")
        if len(parts) != 7:
            continue
        modality, _, emotion, _, _, _, actor_str = parts
        if modality != "03":  # audio-only speech
            continue
        actor = int(actor_str)
        split = "train" if actor <= 18 else ("val" if actor <= 21 else "test")
        silence_candidates.append((split, wav_path, actor))
        if emotion not in RAVDESS_EMOTION_MAP:
            continue
        target_cls = RAVDESS_EMOTION_MAP[emotion]
        records.append(
            {
                "source": "ravdess",
                "split": split,
                "label": target_cls,
                "path": wav_path,
                "clip_id": f"ravdess_{wav_path.stem}",
                "max_windows": 2,
            }
        )

    # 3. FSD50K curated (eval -> test; dev -> stratified 85% train / 15% val by clip)
    fsd_index = raw_dir / "fsd50k" / DATASET_REVISIONS["fsd50k"] / "curated_index.csv"
    if fsd_index.exists():
        dev_by_class: dict[str, list[dict[str, str]]] = {}
        with open(fsd_index, "r", encoding="utf-8") as fh:
            for row in csv.DictReader(fh):
                p = Path(row["path"])
                if not p.exists():
                    continue
                if row["split_source"] == "eval":
                    records.append(
                        {
                            "source": "fsd50k",
                            "split": "test",
                            "label": row["target_class"],
                            "path": p,
                            "clip_id": f"fsd50k_{row['fname']}",
                            "max_windows": 2,
                        }
                    )
                else:
                    dev_by_class.setdefault(row["target_class"], []).append(row)

        for cls_name, rows in dev_by_class.items():
            idx = np.arange(len(rows))
            rng.shuffle(idx)
            n_val = max(1, int(round(0.15 * len(rows))))
            val_set = set(idx[:n_val].tolist())
            for i, row in enumerate(rows):
                split = "val" if i in val_set else "train"
                records.append(
                    {
                        "source": "fsd50k",
                        "split": split,
                        "label": cls_name,
                        "path": Path(row["path"]),
                        "clip_id": f"fsd50k_{row['fname']}",
                        "max_windows": 2,
                    }
                )

    # Build extracted feature arrays per split
    class_to_idx = {cls: i for i, cls in enumerate(TARGET_CLASSES)}
    split_data: dict[str, dict[str, list]] = {
        s: {"mel": [], "mfcc": [], "label": [], "source": [], "clip_id": []}
        for s in ("train", "val", "test")
    }

    for rec in tqdm(records, desc="Extracting windows & features"):
        try:
            audio, loaded_sr = load_audio(rec["path"], target_sr=sr)  # type: ignore[arg-type]
        except Exception as exc:
            raise RuntimeError(
                f"Failed to load source clip {rec['clip_id']} from {rec['path']}."
            ) from exc
        windows = _extract_active_windows(
            audio,
            loaded_sr,
            win_samples,
            hop_samples,
            max_windows=int(rec["max_windows"]),  # type: ignore[arg-type]
        )
        split = str(rec["split"])
        lbl_idx = class_to_idx[str(rec["label"])]
        for w_idx, win in enumerate(windows):
            prep = preprocess_audio(win, sr, cfg.audio, apply_denoise=True, pad_or_trim=True)
            feats = extract_features(prep, cfg.audio)
            split_data[split]["mel"].append(feats.mel_spectrogram)
            split_data[split]["mfcc"].append(feats.mfcc_stack)
            split_data[split]["label"].append(lbl_idx)
            split_data[split]["source"].append(str(rec["source"]))
            split_data[split]["clip_id"].append(f"{rec['clip_id']}_w{w_idx}")

    # Extract genuine RAVDESS room-tone silence windows (capped to match class balance)
    silence_counts = {"train": 0, "val": 0, "test": 0}
    silence_caps = {"train": 260, "val": 60, "test": 90}
    rng.shuffle(silence_candidates)
    for split, wav_path, _ in tqdm(silence_candidates, desc="Extracting real silence frames"):
        if silence_counts[split] >= silence_caps[split]:
            continue
        try:
            audio, loaded_sr = load_audio(wav_path, target_sr=sr)
        except Exception as exc:
            raise RuntimeError(f"Failed to load RAVDESS silence source {wav_path}.") from exc
        s_wins = _extract_ravdess_silence_segments(audio, loaded_sr, win_samples)
        for w_idx, win in enumerate(s_wins):
            if silence_counts[split] >= silence_caps[split]:
                break
            prep = preprocess_audio(win, sr, cfg.audio, apply_denoise=False, pad_or_trim=True)
            feats = extract_features(prep, cfg.audio)
            split_data[split]["mel"].append(feats.mel_spectrogram)
            split_data[split]["mfcc"].append(feats.mfcc_stack)
            split_data[split]["label"].append(class_to_idx["silence"])
            split_data[split]["source"].append("ravdess_room_tone")
            split_data[split]["clip_id"].append(f"silence_{wav_path.stem}_w{w_idx}")
            silence_counts[split] += 1

    processed_dir.mkdir(parents=True, exist_ok=True)
    summary: dict[str, object] = {
        "seed": seed,
        "dataset_revisions": DATASET_REVISIONS,
        "classes": list(TARGET_CLASSES),
        "splits": {},
    }

    for split, payload in split_data.items():
        if not payload["label"]:
            continue
        mel_arr = np.stack(payload["mel"], axis=0).astype(np.float32)
        mfcc_arr = np.stack(payload["mfcc"], axis=0).astype(np.float32)
        lbl_arr = np.array(payload["label"], dtype=np.int64)
        src_arr = np.array(payload["source"])
        cid_arr = np.array(payload["clip_id"])

        out_npz = processed_dir / f"{split}_features.npz"
        np.savez_compressed(
            out_npz,
            mel=mel_arr,
            mfcc=mfcc_arr,
            labels=lbl_arr,
            sources=src_arr,
            clip_ids=cid_arr,
        )
        sha256 = hashlib.sha256()
        with open(out_npz, "rb") as feature_file:
            for chunk in iter(lambda: feature_file.read(1024 * 1024), b""):
                sha256.update(chunk)
        counts = Counter(TARGET_CLASSES[i] for i in lbl_arr.tolist())
        source_counts = Counter(payload["source"])
        summary["splits"][split] = {  # type: ignore[index]
            "total_windows": int(len(lbl_arr)),
            "class_counts": dict(sorted(counts.items())),
            "source_counts": dict(sorted(source_counts.items())),
            "file": str(out_npz),
            "file_bytes": out_npz.stat().st_size,
            "sha256": sha256.hexdigest(),
        }

    # Save a few real test WAVs metadata reference (not committed, local verification only)
    manifest_json = processed_dir / "dataset_summary.json"
    manifest_json.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return summary
