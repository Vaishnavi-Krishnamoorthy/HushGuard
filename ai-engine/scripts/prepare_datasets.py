"""CLI script to download and prepare real acoustic datasets for HushGuard."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from hushguard_ai.config import AI_ENGINE_ROOT, EngineConfig
from hushguard_ai.datasets.downloader import download_all_datasets
from hushguard_ai.datasets.prepare import prepare_window_manifest


def main() -> None:
    cfg = EngineConfig.from_json()
    raw_dir = AI_ENGINE_ROOT / "data" / "raw"
    processed_dir = AI_ENGINE_ROOT / "data" / "processed"

    print("Step 1/2: Downloading verified open-license datasets (ESC-50, RAVDESS, FSD50K curated)...")
    paths = download_all_datasets(raw_dir)
    for name, path in paths.items():
        print(f"  - {name}: {path}")

    print("Step 2/2: Extracting 2.0s windows, preprocessing, and computing Mel + MFCC features...")
    summary = prepare_window_manifest(raw_dir, processed_dir, cfg)
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
