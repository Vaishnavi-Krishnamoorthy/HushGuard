"""Automated tests for audio preprocessing, noise reduction, VAD, and feature extraction."""

from __future__ import annotations

import numpy as np

from hushguard_ai.audio.features import extract_features
from hushguard_ai.audio.preprocessing import preprocess_audio, spectral_gate_denoise
from hushguard_ai.audio.vad import detect_voice_activity
from hushguard_ai.config import EngineConfig
from tests.conftest import make_harmonic_tone


def test_resample_stereo_and_dc_removal(engine_config: EngineConfig) -> None:
    sr_in = 48000
    t = np.linspace(0.0, 1.5, int(sr_in * 1.5), endpoint=False, dtype=np.float32)
    ch1 = 0.2 * np.sin(2.0 * np.pi * 300.0 * t) + 0.15  # DC offset
    ch2 = 0.2 * np.sin(2.0 * np.pi * 300.0 * t) + 0.15
    stereo = np.stack([ch1, ch2], axis=-1)

    prep = preprocess_audio(stereo, sample_rate=sr_in, config=engine_config.audio)
    assert prep.sample_rate == 16000
    assert len(prep.waveform) == engine_config.audio.window_samples
    assert abs(float(np.mean(prep.raw_waveform))) < 1e-4
    assert not prep.is_near_silent


def test_spectral_gating_reduces_stationary_noise() -> None:
    rng = np.random.default_rng(7)
    clean = make_harmonic_tone(duration_s=2.0, sr=16000, f0=240.0, amplitude=0.35)
    noise = rng.normal(0.0, 0.08, size=clean.shape).astype(np.float32)
    noisy = clean + noise

    denoised, noise_est = spectral_gate_denoise(noisy, strength=0.85)
    assert noise_est > 0.0
    err_before = float(np.mean((noisy - clean) ** 2))
    err_after = float(np.mean((denoised - clean) ** 2))
    assert err_after < err_before


def test_silence_detection_and_vad() -> None:
    silence = np.zeros(32000, dtype=np.float32)
    prep_sil = preprocess_audio(silence, sample_rate=16000)
    vad_sil = detect_voice_activity(prep_sil.raw_waveform, sample_rate=16000)
    assert prep_sil.is_near_silent is True
    assert vad_sil.has_activity is False
    assert vad_sil.has_voice_like_activity is False

    voiced = make_harmonic_tone(duration_s=2.0, sr=16000, f0=190.0, amplitude=0.25)
    prep_voice = preprocess_audio(voiced, sample_rate=16000)
    vad_voice = detect_voice_activity(prep_voice.raw_waveform, sample_rate=16000)
    assert prep_voice.is_near_silent is False
    assert vad_voice.has_activity is True
    assert vad_voice.has_voice_like_activity is True


def test_vad_detects_short_transient_impact() -> None:
    wav = np.zeros(32000, dtype=np.float32)
    # Sharp 25ms impulse around 0.8s
    wav[12800:13200] = 0.85 * np.exp(-np.linspace(0, 5, 400, dtype=np.float32))
    vad = detect_voice_activity(wav, sample_rate=16000)
    assert vad.transient_crest_factor > 5.5
    assert vad.has_activity is True


def test_feature_extraction_shapes_and_finiteness(engine_config: EngineConfig) -> None:
    tone = make_harmonic_tone(duration_s=2.0, sr=16000, f0=440.0, amplitude=0.2)
    prep = preprocess_audio(tone, sample_rate=16000, config=engine_config.audio)
    feats = extract_features(prep, config=engine_config.audio)

    expected_t = engine_config.audio.expected_frames
    assert feats.mel_spectrogram.shape == (1, engine_config.audio.n_mels, expected_t)
    assert feats.mfcc_stack.shape == (3, engine_config.audio.n_mfcc, expected_t)
    assert np.all(np.isfinite(feats.mel_spectrogram))
    assert np.all(np.isfinite(feats.mfcc_stack))
    assert feats.spectral_centroid_hz > 200.0
