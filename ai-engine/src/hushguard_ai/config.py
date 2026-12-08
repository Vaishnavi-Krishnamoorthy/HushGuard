"""Configuration management for HushGuard AI Acoustic Distress Engine."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


AI_ENGINE_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG_PATH = AI_ENGINE_ROOT / "configs" / "engine_config.json"

TARGET_CLASSES: tuple[str, ...] = (
    "normal_speech",
    "whispering",
    "shouting",
    "screaming",
    "crying",
    "agitated_speech",
    "laughing",
    "sharp_impacts",
    "door_slamming",
    "glass_breaking",
    "background_noise",
    "vehicle_noise",
    "silence",
)

DISTRESS_CLASSES: frozenset[str] = frozenset(
    {
        "screaming",
        "shouting",
        "agitated_speech",
        "crying",
        "glass_breaking",
        "sharp_impacts",
        "door_slamming",
        "whispering",
    }
)

HIGH_SEVERITY_CLASSES: frozenset[str] = frozenset(
    {"screaming", "glass_breaking", "shouting", "agitated_speech"}
)

BENIGN_CLASSES: frozenset[str] = frozenset(
    {"normal_speech", "laughing", "background_noise", "vehicle_noise", "silence"}
)


@dataclass(slots=True)
class AudioConfig:
    sample_rate: int = 16000
    window_seconds: float = 2.0
    hop_seconds: float = 0.5
    n_fft: int = 1024
    hop_length: int = 256
    win_length: int = 512
    n_mels: int = 64
    n_mfcc: int = 40
    fmin: float = 50.0
    fmax: float = 8000.0
    pre_emphasis: float = 0.97
    noise_reduction_strength: float = 0.75
    target_rms_dbfs: float = -20.0
    silence_rms_threshold: float = 0.005

    @property
    def window_samples(self) -> int:
        return int(round(self.sample_rate * self.window_seconds))

    @property
    def hop_samples(self) -> int:
        return int(round(self.sample_rate * self.hop_seconds))

    @property
    def expected_frames(self) -> int:
        # With center=True STFT padding, number of frames is 1 + window_samples // hop_length
        return 1 + self.window_samples // self.hop_length


@dataclass(slots=True)
class VadConfig:
    frame_length: int = 400
    hop_length: int = 160
    energy_threshold_db: float = -42.0
    min_speech_ratio: float = 0.12
    zcr_max_voiced: float = 0.45
    flatness_max_tonal: float = 0.65


@dataclass(slots=True)
class RiskConfig:
    window_buffer_size: int = 12
    temporal_horizon_seconds: float = 15.0
    min_distress_confidence: float = 0.52
    strong_distress_confidence: float = 0.72
    benign_suppression_confidence: float = 0.60
    hysteresis_hold_windows: int = 3
    hysteresis_decay_rate: float = 0.12
    noise_floor_high_rms: float = 0.12
    noise_floor_penalty: float = 0.15
    risk_thresholds: dict[str, float] = field(
        default_factory=lambda: {
            "LOW": 0.20,
            "ELEVATED": 0.42,
            "HIGH": 0.68,
            "CRITICAL": 0.85,
        }
    )
    class_severity_weights: dict[str, float] = field(
        default_factory=lambda: {
            "screaming": 0.92,
            "glass_breaking": 0.78,
            "shouting": 0.62,
            "agitated_speech": 0.58,
            "sharp_impacts": 0.48,
            "crying": 0.46,
            "door_slamming": 0.40,
            "whispering": 0.30,
            "vehicle_noise": 0.05,
            "background_noise": 0.03,
            "laughing": 0.02,
            "normal_speech": 0.02,
            "silence": 0.0,
        }
    )


@dataclass(slots=True)
class EngineConfig:
    model_version: str = "1.0.0"
    classes: tuple[str, ...] = TARGET_CLASSES
    audio: AudioConfig = field(default_factory=AudioConfig)
    vad: VadConfig = field(default_factory=VadConfig)
    risk_engine: RiskConfig = field(default_factory=RiskConfig)

    @classmethod
    def from_json(cls, path: Path | str | None = None) -> "EngineConfig":
        cfg_path = Path(path) if path else DEFAULT_CONFIG_PATH
        raw: dict[str, Any] = json.loads(cfg_path.read_text(encoding="utf-8"))
        return cls(
            model_version=str(raw.get("model_version", "1.0.0")),
            classes=tuple(raw.get("classes", TARGET_CLASSES)),
            audio=AudioConfig(**raw.get("audio", {})),
            vad=VadConfig(**raw.get("vad", {})),
            risk_engine=RiskConfig(**raw.get("risk_engine", {})),
        )
