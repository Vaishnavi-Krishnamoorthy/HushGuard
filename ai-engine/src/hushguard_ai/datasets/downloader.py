"""Download and verify legitimate public audio datasets (ESC-50, RAVDESS, FSD50K)."""

from __future__ import annotations

import csv
import io
import zipfile
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import requests
from tqdm import tqdm

from hushguard_ai.datasets.catalog import FSD50K_CLASS_RULES


ESC50_ZIP_URL = "https://github.com/karoldvl/ESC-50/archive/refs/heads/master.zip"
RAVDESS_ZIP_URL = "https://huggingface.co/datasets/viks66/ravdess_speech/resolve/main/ravdess.zip"
FSD50K_BASE_URL = "https://huggingface.co/datasets/Fhrozen/FSD50k"

HEADERS = {"User-Agent": "HushGuard-AI-Engine/1.0"}


def _stream_download(url: str, dest: Path, timeout: int = 120) -> Path:
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists() and dest.stat().st_size > 0:
        return dest
    tmp = dest.with_suffix(dest.suffix + ".part")
    with requests.get(url, headers=HEADERS, stream=True, timeout=timeout) as resp:
        resp.raise_for_status()
        total = int(resp.headers.get("Content-Length", 0) or 0)
        with open(tmp, "wb") as fh, tqdm(
            total=total if total > 0 else None,
            unit="B",
            unit_scale=True,
            desc=dest.name,
        ) as bar:
            for chunk in resp.iter_content(chunk_size=1024 * 256):
                if chunk:
                    fh.write(chunk)
                    bar.update(len(chunk))
    tmp.replace(dest)
    return dest


def download_esc50(raw_dir: Path) -> Path:
    """Download and extract ESC-50 from official GitHub repository."""
    target_dir = raw_dir / "esc50"
    marker = target_dir / "ESC-50-master" / "meta" / "esc50.csv"
    if marker.exists():
        return target_dir / "ESC-50-master"

    zip_path = _stream_download(ESC50_ZIP_URL, raw_dir / "archives" / "esc50-master.zip")
    target_dir.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(zip_path, "r") as zf:
        zf.extractall(target_dir)
    return target_dir / "ESC-50-master"


def download_ravdess(raw_dir: Path) -> Path:
    """Download and extract RAVDESS Speech Actors 01-24."""
    target_dir = raw_dir / "ravdess"
    if target_dir.exists() and any(target_dir.rglob("*.wav")):
        return target_dir

    zip_path = _stream_download(RAVDESS_ZIP_URL, raw_dir / "archives" / "ravdess.zip")
    target_dir.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(zip_path, "r") as zf:
        zf.extractall(target_dir)
    return target_dir


def _select_fsd50k_clips(split: str, labels_dir: Path) -> list[tuple[str, str, str]]:
    """Select curated FSD50K clips matching target classes without confounders."""
    csv_path = labels_dir / f"{split}.csv"
    if not csv_path.exists():
        url = f"{FSD50K_BASE_URL}/raw/main/labels/{split}.csv"
        resp = requests.get(url, headers=HEADERS, timeout=60)
        resp.raise_for_status()
        csv_path.parent.mkdir(parents=True, exist_ok=True)
        csv_path.write_text(resp.text, encoding="utf-8")

    rows = list(csv.DictReader(io.StringIO(csv_path.read_text(encoding="utf-8"))))
    selected: list[tuple[str, str, str]] = []  # (fname, target_class, raw_labels)
    seen_fnames: set[str] = set()

    # Prioritize rarer/distress classes first so they aren't claimed by generic speech/noise
    priority_order = [
        "whispering",
        "crying",
        "screaming",
        "shouting",
        "door_slamming",
        "glass_breaking",
        "sharp_impacts",
        "laughing",
        "vehicle_noise",
        "normal_speech",
        "background_noise",
    ]
    cap_key = "max_dev" if split == "dev" else "max_eval"

    for target_cls in priority_order:
        rule = FSD50K_CLASS_RULES[target_cls]
        req_any: set[str] = rule["require_any"]  # type: ignore[assignment]
        req_all: set[str] = rule["require_all"]  # type: ignore[assignment]
        exc: set[str] = rule["exclude"]  # type: ignore[assignment]
        cap: int = int(rule[cap_key])  # type: ignore[arg-type]

        count = 0
        for row in rows:
            fname = row["fname"].strip()
            if fname in seen_fnames:
                continue
            labels = {lbl.strip() for lbl in row["labels"].split(",")}
            if not (labels & req_any):
                continue
            if req_all and not req_all.issubset(labels):
                continue
            if labels & exc:
                continue
            selected.append((fname, target_cls, row["labels"]))
            seen_fnames.add(fname)
            count += 1
            if count >= cap:
                break

    return selected


def _download_single_fsd_clip(split: str, fname: str, out_path: Path) -> bool:
    if out_path.exists() and out_path.stat().st_size > 1000:
        return True
    url = f"{FSD50K_BASE_URL}/resolve/main/clips/{split}/{fname}.wav"
    try:
        resp = requests.get(url, headers=HEADERS, timeout=45)
        if resp.status_code == 200 and len(resp.content) > 1000:
            out_path.parent.mkdir(parents=True, exist_ok=True)
            out_path.write_bytes(resp.content)
            return True
    except Exception:
        return False
    return False


def download_fsd50k_curated(
    raw_dir: Path,
    max_workers: int = 12,
) -> tuple[Path, list[dict[str, str]]]:
    """Download curated FSD50K dev and eval WAV clips for all target classes."""
    fsd_dir = raw_dir / "fsd50k"
    labels_dir = fsd_dir / "labels"
    index_rows: list[dict[str, str]] = []
    tasks: list[tuple[str, str, Path]] = []

    for split in ("dev", "eval"):
        selected = _select_fsd50k_clips(split, labels_dir)
        for fname, target_cls, raw_labels in selected:
            clip_path = fsd_dir / "clips" / split / f"{fname}.wav"
            tasks.append((split, fname, clip_path))
            index_rows.append(
                {
                    "split_source": split,
                    "fname": fname,
                    "target_class": target_cls,
                    "raw_labels": raw_labels,
                    "path": str(clip_path),
                }
            )

    missing = [(s, fn, p) for (s, fn, p) in tasks if not (p.exists() and p.stat().st_size > 1000)]
    if missing:
        with ThreadPoolExecutor(max_workers=max_workers) as pool:
            futures = {
                pool.submit(_download_single_fsd_clip, s, fn, p): (s, fn)
                for (s, fn, p) in missing
            }
            for fut in tqdm(as_completed(futures), total=len(futures), desc="FSD50K clips"):
                fut.result()

    # Keep only rows whose WAV files exist and are non-empty
    verified_rows = [
        row
        for row in index_rows
        if Path(row["path"]).exists() and Path(row["path"]).stat().st_size > 1000
    ]

    manifest_csv = fsd_dir / "curated_index.csv"
    manifest_csv.parent.mkdir(parents=True, exist_ok=True)
    with open(manifest_csv, "w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(
            fh, fieldnames=["split_source", "fname", "target_class", "raw_labels", "path"]
        )
        writer.writeheader()
        writer.writerows(verified_rows)

    return fsd_dir, verified_rows


def download_all_datasets(raw_dir: Path) -> dict[str, Path]:
    """Download ESC-50, RAVDESS, and curated FSD50K into raw_dir."""
    raw_dir.mkdir(parents=True, exist_ok=True)
    esc_dir = download_esc50(raw_dir)
    ravdess_dir = download_ravdess(raw_dir)
    fsd_dir, _ = download_fsd50k_curated(raw_dir)
    return {
        "esc50": esc_dir,
        "ravdess": ravdess_dir,
        "fsd50k": fsd_dir,
    }
