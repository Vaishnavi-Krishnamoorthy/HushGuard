"""CLI tool to run ONNX/PyTorch streaming inference + risk assessment on an audio file."""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from hushguard_ai.audio.preprocessing import load_audio
from hushguard_ai.audio.streaming import AudioStreamProcessor
from hushguard_ai.config import EngineConfig
from hushguard_ai.inference.classifier import AcousticClassifier
from hushguard_ai.integration.schemas import AcousticAnalysisResponse
from hushguard_ai.risk.engine import RiskAssessmentEngine


def main() -> None:
    parser = argparse.ArgumentParser(description="Analyze an audio file with HushGuard AI")
    parser.add_argument("audio_path", type=Path, help="Path to WAV/FLAC audio file")
    parser.add_argument("--backend", choices=["auto", "onnx", "pytorch"], default="auto")
    args = parser.parse_args()

    cfg = EngineConfig.from_json()
    classifier = AcousticClassifier(config=cfg, backend=args.backend)
    risk = RiskAssessmentEngine(cfg)

    wav, sr = load_audio(args.audio_path, target_sr=cfg.audio.sample_rate)
    audio_end = datetime.now(timezone.utc)
    stream = AudioStreamProcessor(
        cfg.audio,
        start_time=audio_end - timedelta(seconds=len(wav) / sr),
    )
    chunk_size = int(0.5 * sr)
    results = []
    for start in range(0, len(wav), chunk_size):
        for win in stream.push_chunk(wav[start : start + chunk_size], sample_rate=sr):
            pred = classifier.predict_waveform(win.waveform, win.sample_rate)
            assessment = risk.evaluate(
                pred,
                timestamp=win.timestamp,
                evidence_start=stream.start_time + timedelta(seconds=win.start_offset_seconds),
                evidence_end=stream.start_time + timedelta(seconds=win.end_offset_seconds),
            )
            results.append(AcousticAnalysisResponse.from_assessment(assessment).model_dump())

    for win in stream.flush():
        pred = classifier.predict_waveform(win.waveform, win.sample_rate)
        assessment = risk.evaluate(
            pred,
            timestamp=win.timestamp,
            evidence_start=stream.start_time + timedelta(seconds=win.start_offset_seconds),
            evidence_end=stream.start_time + timedelta(seconds=win.end_offset_seconds),
        )
        results.append(AcousticAnalysisResponse.from_assessment(assessment).model_dump())

    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
