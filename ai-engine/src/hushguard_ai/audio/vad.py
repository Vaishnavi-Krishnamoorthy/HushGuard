"""Energy, zero-crossing, and spectral-flatness Voice/Acoustic Activity Detection."""

from __future__ import annotations

from dataclasses import dataclass

import librosa
import numpy as np

from hushguard_ai.config import VadConfig


@dataclass(slots=True)
class VadResult:
    """Summary of acoustic/voice activity within an audio window."""

    has_activity: bool
    has_voice_like_activity: bool
    active_frame_ratio: float
    voiced_frame_ratio: float
    mean_frame_db: float
    peak_frame_db: float
    transient_crest_factor: float


def detect_voice_activity(
    waveform: np.ndarray,
    sample_rate: int = 16000,
    config: VadConfig | None = None,
) -> VadResult:
    """Detect general acoustic activity and voice-like tonal frames in a window."""
    cfg = config or VadConfig()
    audio = np.asarray(waveform, dtype=np.float32)

    if len(audio) < cfg.frame_length or float(np.max(np.abs(audio))) < 1e-6:
        return VadResult(
            has_activity=False,
            has_voice_like_activity=False,
            active_frame_ratio=0.0,
            voiced_frame_ratio=0.0,
            mean_frame_db=-120.0,
            peak_frame_db=-120.0,
            transient_crest_factor=0.0,
        )

    frames = librosa.util.frame(
        audio, frame_length=cfg.frame_length, hop_length=cfg.hop_length
    )
    frame_rms = np.sqrt(np.mean(frames**2, axis=0) + 1e-12)
    frame_db = 20.0 * np.log10(np.maximum(frame_rms, 1e-8))

    # Zero-crossing rate per frame
    signs = np.signbit(frames)
    zcr = np.mean(signs[1:, :] != signs[:-1, :], axis=0)

    # Spectral flatness via frame FFT power spectrum
    window = np.hanning(cfg.frame_length).astype(np.float32)[:, None]
    spec = np.abs(np.fft.rfft(frames * window, axis=0)) ** 2 + 1e-12
    geo_mean = np.exp(np.mean(np.log(spec), axis=0))
    arith_mean = np.mean(spec, axis=0)
    flatness = geo_mean / np.maximum(arith_mean, 1e-12)

    # Adaptive threshold: at least energy_threshold_db, or +6 dB above noise floor percentile
    noise_db = float(np.percentile(frame_db, 15))
    adaptive_thresh = max(cfg.energy_threshold_db, min(noise_db + 6.0, -24.0))

    active_mask = frame_db > adaptive_thresh
    voiced_mask = active_mask & (zcr <= cfg.zcr_max_voiced) & (flatness <= cfg.flatness_max_tonal)

    active_ratio = float(np.mean(active_mask))
    voiced_ratio = float(np.mean(voiced_mask))

    overall_rms = float(np.sqrt(np.mean(audio**2)) + 1e-8)
    crest_factor = float(np.max(np.abs(audio)) / overall_rms)

    # Short sharp impacts can have low active_ratio but high crest factor and peak dB
    peak_db = float(np.max(frame_db))
    has_transient = (crest_factor >= 5.5) and (peak_db > cfg.energy_threshold_db + 10.0)
    has_activity = (active_ratio >= cfg.min_speech_ratio) or has_transient
    has_voice = voiced_ratio >= cfg.min_speech_ratio

    return VadResult(
        has_activity=bool(has_activity),
        has_voice_like_activity=bool(has_voice),
        active_frame_ratio=active_ratio,
        voiced_frame_ratio=voiced_ratio,
        mean_frame_db=float(np.mean(frame_db)),
        peak_frame_db=peak_db,
        transient_crest_factor=crest_factor,
    )
