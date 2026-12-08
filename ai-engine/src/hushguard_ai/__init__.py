"""HushGuard AI Acoustic Distress Detection Engine."""

from hushguard_ai.config import (
    BENIGN_CLASSES,
    DISTRESS_CLASSES,
    HIGH_SEVERITY_CLASSES,
    TARGET_CLASSES,
    EngineConfig,
)

__version__ = "1.0.0"

__all__ = [
    "BENIGN_CLASSES",
    "DISTRESS_CLASSES",
    "EngineConfig",
    "HIGH_SEVERITY_CLASSES",
    "TARGET_CLASSES",
    "__version__",
]
