"""CLI script to download pinned corpora and prepare real HushGuard audio features."""

from __future__ import annotations

import json
import sys
import argparse
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from hushguard_ai.config import AI_ENGINE_ROOT, EngineConfig
from hushguard_ai.datasets.downloader import download_all_datasets
from hushguard_ai.datasets.prepare import prepare_window_manifest


def main() -> None:
    parser = argparse.ArgumentParser(description="Download pinned corpora and prepare leakage-free features.")
    parser.add_argument("--seed", type=int, default=42, help="Seed used for FSD50K train/validation assignment.")
    args = parser.parse_args()

    cfg = EngineConfig.from_json()
    raw_dir = AI_ENGINE_ROOT / "data" / "raw"
    processed_dir = AI_ENGINE_ROOT / "data" / "processed"

    print(
        "Step 1/2: Downloading pinned dataset snapshots and verifying FSD50K clip licenses "
        "(ESC-50, RAVDESS, curated FSD50K)..."
    )
    paths = download_all_datasets(raw_dir)
    for name, path in paths.items():
        print(f"  - {name}: {path}")

    print("Step 2/2: Extracting 2.0s windows, preprocessing, and computing Mel + MFCC features...")
    summary = prepare_window_manifest(raw_dir, processed_dir, cfg, seed=args.seed)
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
