"""Acoustic feature extraction (Log-Mel Spectrogram, MFCC+Deltas, and descriptors)."""

from __future__ import annotations

from dataclasses import dataclass

import librosa
import numpy as np

from hushguard_ai.audio.preprocessing import PreprocessedAudio
from hushguard_ai.config import AudioConfig


@dataclass(slots=True)
class AcousticFeatures:
    """Feature tensors and scalar acoustic descriptors for inference and risk scoring."""

    mel_spectrogram: np.ndarray  # shape: (1, n_mels, T)
    mfcc_stack: np.ndarray       # shape: (3, n_mfcc, T) -> [MFCC, delta, delta2]
    spectral_centroid_hz: float
    spectral_rolloff_hz: float
    zero_crossing_rate: float
    crest_factor: float
    raw_dbfs: float
    is_near_silent: bool


def _per_channel_standardize(arr: np.ndarray) -> np.ndarray:
    """Zero-mean unit-variance normalization per frequency/coefficient bin."""
    mean = np.mean(arr, axis=-1, keepdims=True)
    std = np.std(arr, axis=-1, keepdims=True)
    return ((arr - mean) / np.maximum(std, 1e-5)).astype(np.float32)


def _pad_or_crop_frames(feat: np.ndarray, target_frames: int) -> np.ndarray:
    t = feat.shape[-1]
    if t == target_frames:
        return feat
    if t > target_frames:
        return feat[..., :target_frames]
    pad_width = [(0, 0)] * (feat.ndim - 1) + [(0, target_frames - t)]
    return np.pad(feat, pad_width, mode="edge")


def extract_features(
    preprocessed: PreprocessedAudio,
    config: AudioConfig | None = None,
) -> AcousticFeatures:
    """Extract normalized Log-Mel, MFCC+Delta+Delta2, and scalar acoustic descriptors."""
    cfg = config or AudioConfig()
    y = preprocessed.waveform
    sr = cfg.sample_rate
    target_t = cfg.expected_frames

    # Pre-emphasis emphasizes high-frequency scream/glass/consonant energy
    y_emph = librosa.effects.preemphasis(y, coef=cfg.pre_emphasis) if len(y) > 1 else y

    mel = librosa.feature.melspectrogram(
        y=y_emph,
        sr=sr,
        n_fft=cfg.n_fft,
        hop_length=cfg.hop_length,
        win_length=cfg.win_length,
        n_mels=cfg.n_mels,
        fmin=cfg.fmin,
        fmax=min(cfg.fmax, sr / 2.0),
        power=2.0,
    )
    log_mel = librosa.power_to_db(mel + 1e-10, ref=1.0, top_db=80.0).astype(np.float32)
    log_mel = _pad_or_crop_frames(log_mel, target_t)

    # Use global per-sample standardization for non-silent clips; keep silent flat near -80 dB cue
    if preprocessed.is_near_silent:
        mel_norm = np.full_like(log_mel, -3.0, dtype=np.float32)
        mfcc_stack = np.zeros((3, cfg.n_mfcc, target_t), dtype=np.float32)
    else:
        mel_mean = float(np.mean(log_mel))
        mel_std = float(np.std(log_mel))
        mel_norm = ((log_mel - mel_mean) / max(mel_std, 1e-5)).astype(np.float32)

        mfcc = librosa.feature.mfcc(
            S=log_mel,
            sr=sr,
            n_mfcc=cfg.n_mfcc,
        ).astype(np.float32)
        delta = librosa.feature.delta(mfcc, width=5, mode="nearest").astype(np.float32)
        delta2 = librosa.feature.delta(mfcc, width=5, order=2, mode="nearest").astype(np.float32)
        mfcc_stack = np.stack(
            [
                _per_channel_standardize(mfcc),
                _per_channel_standardize(delta),
                _per_channel_standardize(delta2),
            ],
            axis=0,
        )

    # Scalar descriptors from raw/denoised audio
    raw = preprocessed.raw_waveform
    rms = float(np.sqrt(np.mean(raw**2)) + 1e-8)
    crest = float(np.max(np.abs(raw)) / rms) if len(raw) > 0 else 0.0

    if preprocessed.is_near_silent or float(np.max(np.abs(y))) < 1e-6:
        centroid = 0.0
        rolloff = 0.0
        zcr = 0.0
    else:
        centroid = float(
            np.mean(
                librosa.feature.spectral_centroid(
                    y=y, sr=sr, n_fft=cfg.n_fft, hop_length=cfg.hop_length
                )
            )
        )
        rolloff = float(
            np.mean(
                librosa.feature.spectral_rolloff(
                    y=y, sr=sr, n_fft=cfg.n_fft, hop_length=cfg.hop_length
                )
            )
        )
        zcr = float(
            np.mean(librosa.feature.zero_crossing_rate(y=y, hop_length=cfg.hop_length))
        )

    return AcousticFeatures(
        mel_spectrogram=mel_norm[np.newaxis, ...],
        mfcc_stack=mfcc_stack,
        spectral_centroid_hz=centroid,
        spectral_rolloff_hz=rolloff,
        zero_crossing_rate=zcr,
        crest_factor=crest,
        raw_dbfs=preprocessed.raw_dbfs,
        is_near_silent=preprocessed.is_near_silent,
    )
