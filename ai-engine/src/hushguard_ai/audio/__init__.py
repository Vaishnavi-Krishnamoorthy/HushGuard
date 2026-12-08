"""Audio preprocessing, VAD, feature extraction, and streaming modules."""

from hushguard_ai.audio.features import AcousticFeatures, extract_features
from hushguard_ai.audio.preprocessing import PreprocessedAudio, load_audio, preprocess_audio
from hushguard_ai.audio.streaming import AudioStreamProcessor, StreamWindow
from hushguard_ai.audio.vad import VadResult, detect_voice_activity

__all__ = [
    "AcousticFeatures",
    "AudioStreamProcessor",
    "PreprocessedAudio",
    "StreamWindow",
    "VadResult",
    "detect_voice_activity",
    "extract_features",
    "load_audio",
    "preprocess_audio",
]
