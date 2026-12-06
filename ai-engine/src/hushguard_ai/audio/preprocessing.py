"""Audio loading, resampling, spectral-gating noise reduction, and normalization."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import librosa
import numpy as np
import soundfile as sf

from hushguard_ai.config import AudioConfig


@dataclass(slots=True)
class PreprocessedAudio:
    """Container holding preprocessed waveform and raw acoustic level metrics."""

    waveform: np.ndarray
    raw_waveform: np.ndarray
    sample_rate: int
    raw_rms: float
    raw_dbfs: float
    peak_amplitude: float
    estimated_noise_floor_rms: float
    is_near_silent: bool


def _compute_dbfs(rms: float) -> float:
    return float(20.0 * np.log10(max(rms, 1e-8)))


def load_audio(path: Path | str, target_sr: int = 16000) -> tuple[np.ndarray, int]:
    """Load an audio file as mono float32 resampled to target_sr."""
    file_path = Path(path)
    try:
        data, sr = sf.read(str(file_path), dtype="float32", always_2d=True)
        mono = np.mean(data, axis=1, dtype=np.float32)
    except Exception:
        mono, sr = librosa.load(str(file_path), sr=None, mono=True)
        mono = mono.astype(np.float32, copy=False)

    if sr != target_sr:
        mono = librosa.resample(mono, orig_sr=sr, target_sr=target_sr).astype(np.float32)
    return mono, target_sr


def fit_window(waveform: np.ndarray, target_samples: int) -> np.ndarray:
    """Pad with edge-fade silence or center-crop waveform to exact target_samples."""
    n = len(waveform)
    if n == target_samples:
        return waveform.astype(np.float32, copy=False)
    if n > target_samples:
        start = (n - target_samples) // 2
        return waveform[start : start + target_samples].astype(np.float32, copy=False)
    out = np.zeros(target_samples, dtype=np.float32)
    out[:n] = waveform
    return out


def spectral_gate_denoise(
    waveform: np.ndarray,
    n_fft: int = 512,
    hop_length: int = 128,
    strength: float = 0.75,
) -> tuple[np.ndarray, float]:
    """Apply soft spectral gating to attenuate stationary background noise.

    Uses the 15th-percentile frame magnitude per frequency bin as the stationary
    noise floor estimate and applies smoothed Wiener-like attenuation so sharp
    transients (impacts, glass breaking, screams) remain intact.
    """
    if len(waveform) < n_fft or np.allclose(waveform, 0.0):
        return waveform.copy(), 0.0

    stft = librosa.stft(waveform, n_fft=n_fft, hop_length=hop_length, window="hann")
    mag = np.abs(stft)
    phase = np.exp(1j * np.angle(stft))

    # Estimate noise floor from quiet frames when the signal has dynamic variation;
    # otherwise bound by the broadband median so continuous tonal harmonics are preserved.
    frame_energy = np.mean(mag**2, axis=0)
    p20 = float(np.percentile(frame_energy, 20))
    p80 = float(np.percentile(frame_energy, 80))
    if p80 > 2.5 * max(p20, 1e-12):
        quiet_frames = frame_energy <= max(p20, 1e-12)
        noise_profile = np.mean(mag[:, quiet_frames], axis=1, keepdims=True)
    else:
        per_bin_p15 = np.percentile(mag, 15, axis=1, keepdims=True)
        broadband_cap = float(np.median(per_bin_p15)) * 1.25
        noise_profile = np.minimum(per_bin_p15, broadband_cap)

    estimated_noise_rms = float(np.sqrt(np.mean(noise_profile**2)) / np.sqrt(n_fft))

    # Power-domain Wiener spectral subtraction so high-SNR signal bins stay near gain=1.0
    alpha = 1.0 + 0.8 * strength
    noise_power = (noise_profile * alpha) ** 2
    sig_power = mag**2
    wiener_gain = np.sqrt(np.maximum(sig_power - noise_power, 0.0) / np.maximum(sig_power, 1e-12))
    gain = np.clip(wiener_gain, 0.12, 1.0)
    # Smooth gain slightly across time (axis=1) to suppress musical noise without smearing narrowband harmonics
    kernel = np.array([0.2, 0.6, 0.2], dtype=np.float32)
    gain = np.apply_along_axis(lambda row: np.convolve(row, kernel, mode="same"), 1, gain)

    denoised_stft = (mag * gain) * phase
    denoised = librosa.istft(
        denoised_stft,
        hop_length=hop_length,
        window="hann",
        length=len(waveform),
    ).astype(np.float32)
    return denoised, estimated_noise_rms


def preprocess_audio(
    waveform: np.ndarray,
    sample_rate: int,
    config: AudioConfig | None = None,
    *,
    apply_denoise: bool = True,
    pad_or_trim: bool = True,
) -> PreprocessedAudio:
    """Clean, denoise, and bounded-normalize an audio waveform."""
    cfg = config or AudioConfig()
    audio = np.asarray(waveform, dtype=np.float32)
    if audio.ndim > 1:
        audio = np.mean(audio, axis=-1, dtype=np.float32)
    audio = np.nan_to_num(audio, nan=0.0, posinf=1.0, neginf=-1.0)

    if sample_rate != cfg.sample_rate and len(audio) > 0:
        audio = librosa.resample(audio, orig_sr=sample_rate, target_sr=cfg.sample_rate).astype(
            np.float32
        )

    if pad_or_trim:
        audio = fit_window(audio, cfg.window_samples)

    # Remove DC offset
    if len(audio) > 0:
        audio = audio - float(np.mean(audio))

    raw_waveform = audio.copy()
    raw_rms = float(np.sqrt(np.mean(audio**2))) if len(audio) > 0 else 0.0
    raw_dbfs = _compute_dbfs(raw_rms)
    peak_amp = float(np.max(np.abs(audio))) if len(audio) > 0 else 0.0
    is_near_silent = raw_rms < cfg.silence_rms_threshold

    if is_near_silent or len(audio) == 0:
        return PreprocessedAudio(
            waveform=audio,
            raw_waveform=raw_waveform,
            sample_rate=cfg.sample_rate,
            raw_rms=raw_rms,
            raw_dbfs=raw_dbfs,
            peak_amplitude=peak_amp,
            estimated_noise_floor_rms=raw_rms,
            is_near_silent=True,
        )

    if apply_denoise and cfg.noise_reduction_strength > 0:
        cleaned, noise_floor = spectral_gate_denoise(
            audio, strength=cfg.noise_reduction_strength
        )
    else:
        cleaned = audio
        noise_floor = float(np.percentile(np.abs(audio), 15))

    # Bounded RMS normalization (+18 dB max gain) so quiet ambient does not explode
    cleaned_rms = float(np.sqrt(np.mean(cleaned**2)))
    target_rms = float(10.0 ** (cfg.target_rms_dbfs / 20.0))
    if cleaned_rms > 1e-6:
        max_gain = 8.0  # ~18 dB ceiling
        gain = min(target_rms / cleaned_rms, max_gain)
        cleaned = cleaned * gain

    peak_after = float(np.max(np.abs(cleaned)))
    if peak_after > 0.98:
        cleaned = cleaned * (0.98 / peak_after)

    return PreprocessedAudio(
        waveform=cleaned.astype(np.float32, copy=False),
        raw_waveform=raw_waveform,
        sample_rate=cfg.sample_rate,
        raw_rms=raw_rms,
        raw_dbfs=raw_dbfs,
        peak_amplitude=peak_amp,
        estimated_noise_floor_rms=noise_floor,
        is_near_silent=False,
    )
