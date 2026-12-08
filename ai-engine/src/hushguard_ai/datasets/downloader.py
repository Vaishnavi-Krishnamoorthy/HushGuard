"""Download and verify legitimate public audio datasets (ESC-50, RAVDESS, FSD50K)."""

from __future__ import annotations

import csv
import json
import io
import shutil
import time
import zipfile
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path, PurePosixPath

import requests
from tqdm import tqdm

from hushguard_ai.datasets.catalog import DATASET_REVISIONS, FSD50K_CLASS_RULES


ESC50_ZIP_URL = f"https://github.com/karoldvl/ESC-50/archive/{DATASET_REVISIONS['esc50']}.zip"
RAVDESS_ZIP_URL = (
    "https://huggingface.co/datasets/viks66/ravdess_speech/resolve/"
    f"{DATASET_REVISIONS['ravdess_speech_mirror']}/ravdess.zip"
)
FSD50K_BASE_URL = "https://huggingface.co/datasets/Fhrozen/FSD50k"

HEADERS = {"User-Agent": "HushGuard-AI-Engine/1.0"}


def _stream_download(url: str, dest: Path, timeout: int = 120) -> Path:
    """Download atomically, resuming an interrupted `.part` file when supported."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists() and dest.stat().st_size > 0:
        return dest
    tmp = dest.with_suffix(dest.suffix + ".part")
    existing = tmp.stat().st_size if tmp.exists() else 0
    headers = dict(HEADERS)
    if existing:
        headers["Range"] = f"bytes={existing}-"

    with requests.get(url, headers=headers, stream=True, timeout=timeout) as resp:
        if existing and resp.status_code == 416:
            resp.close()
            tmp.unlink(missing_ok=True)
            return _stream_download(url, dest, timeout)
        resp.raise_for_status()
        if existing and resp.status_code == 206:
            content_range = resp.headers.get("Content-Range", "")
            if not content_range.startswith(f"bytes {existing}-"):
                raise IOError(f"Unexpected Content-Range while resuming {url}: {content_range!r}")
            total = int(content_range.rsplit("/", 1)[1])
            mode = "ab"
        else:
            # The server ignored Range; the response starts at byte zero.
            existing = 0
            total = int(resp.headers.get("Content-Length", 0) or 0)
            mode = "wb"
        with open(tmp, mode) as fh, tqdm(
            total=total if total > 0 else None,
            initial=existing,
            unit="B",
            unit_scale=True,
            desc=dest.name,
        ) as bar:
            for chunk in resp.iter_content(chunk_size=1024 * 256):
                if chunk:
                    fh.write(chunk)
                    bar.update(len(chunk))
    if total > 0 and tmp.stat().st_size != total:
        raise IOError(f"Incomplete download for {url}: expected {total} bytes, got {tmp.stat().st_size}")
    tmp.replace(dest)
    return dest


def download_esc50(raw_dir: Path) -> Path:
    """Download and extract ESC-50 from official GitHub repository."""
    target_dir = raw_dir / "esc50"
    complete_dirs = [
        repo_dir
        for repo_dir in target_dir.glob("ESC-50-*")
        if (repo_dir / "meta" / "esc50.csv").exists()
        and len(list((repo_dir / "audio").glob("*.wav"))) >= 2000
    ]
    if complete_dirs:
        return sorted(complete_dirs)[0]

    zip_path = _stream_download(ESC50_ZIP_URL, raw_dir / "archives" / "esc50-master.zip")
    if target_dir.exists():
        shutil.rmtree(target_dir)
    target_dir.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(zip_path, "r") as zf:
        corrupt_member = zf.testzip()
        if corrupt_member is not None:
            raise zipfile.BadZipFile(f"Corrupt ESC-50 archive member: {corrupt_member}")
        for member in zf.infolist():
            path = PurePosixPath(member.filename)
            parts = path.parts
            if not parts or ".." in parts or path.is_absolute():
                continue
            relative_parts = parts[1:]
            keep_member = (
                relative_parts in (("LICENSE",), ("README.md",), ("meta", "esc50.csv"))
                or (
                    len(relative_parts) == 2
                    and relative_parts[0] == "audio"
                    and relative_parts[1].lower().endswith(".wav")
                )
            )
            if keep_member:
                zf.extract(member, target_dir)
    complete_dirs = [
        repo_dir
        for repo_dir in target_dir.glob("ESC-50-*")
        if (repo_dir / "meta" / "esc50.csv").exists()
        and len(list((repo_dir / "audio").glob("*.wav"))) >= 2000
    ]
    if not complete_dirs:
        raise RuntimeError("ESC-50 extraction is incomplete; expected metadata and 2,000 audio clips.")
    return sorted(complete_dirs)[0]


def download_ravdess(raw_dir: Path) -> Path:
    """Download and extract RAVDESS Speech Actors 01-24."""
    target_dir = raw_dir / "ravdess"
    if target_dir.exists() and len(list(target_dir.rglob("*.wav"))) >= 1440:
        return target_dir

    zip_path = _stream_download(RAVDESS_ZIP_URL, raw_dir / "archives" / "ravdess.zip")
    if target_dir.exists():
        shutil.rmtree(target_dir)
    target_dir.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(zip_path, "r") as zf:
        corrupt_member = zf.testzip()
        if corrupt_member is not None:
            raise zipfile.BadZipFile(f"Corrupt RAVDESS archive member: {corrupt_member}")
        zf.extractall(target_dir)
    if len(list(target_dir.rglob("*.wav"))) < 1440:
        raise RuntimeError("RAVDESS extraction is incomplete; expected 1,440 speech audio clips.")
    return target_dir


def _select_fsd50k_clips(split: str, labels_dir: Path) -> list[tuple[str, str, str]]:
    """Select curated FSD50K clips matching target classes without confounders."""
    csv_path = labels_dir / f"{split}.csv"
    if not csv_path.exists():
        url = f"{FSD50K_BASE_URL}/raw/{DATASET_REVISIONS['fsd50k']}/labels/{split}.csv"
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
    url = f"{FSD50K_BASE_URL}/resolve/{DATASET_REVISIONS['fsd50k']}/clips/{split}/{fname}.wav"
    for attempt in range(3):
        try:
            resp = requests.get(url, headers=HEADERS, timeout=45)
            if resp.status_code == 200 and len(resp.content) > 1000:
                out_path.parent.mkdir(parents=True, exist_ok=True)
                tmp_path = out_path.with_suffix(out_path.suffix + ".part")
                tmp_path.write_bytes(resp.content)
                tmp_path.replace(out_path)
                return True
        except requests.RequestException:
            pass
        if attempt < 2:
            time.sleep(2**attempt)
    return False


def _load_fsd_clip_metadata(split: str, fsd_dir: Path) -> dict[str, dict[str, object]]:
    """Load pinned per-clip rights and uploader metadata from the FSD50K release."""
    metadata_dir = fsd_dir / "metadata"
    metadata_path = metadata_dir / f"{split}_clips_info_FSD50K.json"
    if not metadata_path.exists():
        url = (
            f"{FSD50K_BASE_URL}/resolve/{DATASET_REVISIONS['fsd50k']}"
            f"/metadata/{metadata_path.name}"
        )
        resp = requests.get(url, headers=HEADERS, timeout=120)
        resp.raise_for_status()
        metadata_dir.mkdir(parents=True, exist_ok=True)
        metadata_path.write_bytes(resp.content)

    payload = json.loads(metadata_path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError(f"Unexpected FSD50K {split} clip metadata format.")
    return {str(key): value for key, value in payload.items() if isinstance(value, dict)}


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
        clip_metadata = _load_fsd_clip_metadata(split, fsd_dir)
        for fname, target_cls, raw_labels in selected:
            clip_path = fsd_dir / "clips" / split / f"{fname}.wav"
            tasks.append((split, fname, clip_path))
            metadata = clip_metadata.get(fname)
            if metadata is None:
                raise ValueError(f"Missing FSD50K {split} clip metadata for id {fname}.")
            clip_license = str(metadata.get("license", "")).strip()
            if not clip_license:
                raise ValueError(f"Missing FSD50K clip license for {split}/{fname}.")
            index_rows.append(
                {
                    "split_source": split,
                    "fname": fname,
                    "target_class": target_cls,
                    "raw_labels": raw_labels,
                    "path": str(clip_path),
                    "license": clip_license,
                    "uploader": str(metadata.get("uploader", "")).strip(),
                    "title": str(metadata.get("title", "")).strip(),
                }
            )

    missing = [(s, fn, p) for (s, fn, p) in tasks if not (p.exists() and p.stat().st_size > 1000)]
    if missing:
        with ThreadPoolExecutor(max_workers=max_workers) as pool:
            futures = {
                pool.submit(_download_single_fsd_clip, s, fn, p): (s, fn)
                for (s, fn, p) in missing
            }
            failed: list[tuple[str, str]] = []
            for fut in tqdm(as_completed(futures), total=len(futures), desc="FSD50K clips"):
                if not fut.result():
                    failed.append(futures[fut])
            if failed:
                sample = ", ".join(f"{split}/{fname}" for split, fname in failed[:10])
                raise RuntimeError(
                    f"Failed to download {len(failed)} selected FSD50K clips after retries: {sample}"
                )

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
            fh,
            fieldnames=[
                "split_source",
                "fname",
                "target_class",
                "raw_labels",
                "path",
                "license",
                "uploader",
                "title",
            ],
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
