"""Download pinned public audio datasets with cache and source-integrity checks."""

from __future__ import annotations

import csv
import hashlib
import io
import json
import re
import shutil
import stat
import time
import zipfile
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path, PurePosixPath
from typing import Any
from urllib.parse import urljoin

import requests
from tqdm import tqdm

from hushguard_ai.datasets.catalog import (
    DATASET_ARCHIVE_SHA256,
    DATASET_REVISIONS,
    FSD50K_CLASS_RULES,
)


ESC50_ZIP_URL = (
    f"https://github.com/karoldvl/ESC-50/archive/{DATASET_REVISIONS['esc50']}.zip"
)
RAVDESS_ZIP_URL = (
    "https://huggingface.co/datasets/viks66/ravdess_speech/resolve/"
    f"{DATASET_REVISIONS['ravdess_speech_mirror']}/ravdess.zip"
)
FSD50K_BASE_URL = "https://huggingface.co/datasets/Fhrozen/FSD50k"
HEADERS = {"User-Agent": "HushGuard-AI-Engine/1.0"}
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_GIT_SHA1_RE = re.compile(r"^[0-9a-f]{40}$")
MAX_FSD50K_CLIP_BYTES = 128 * 1024 * 1024


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _git_blob_sha1(path: Path, size: int | None = None) -> str:
    file_size = path.stat().st_size if size is None else size
    digest = hashlib.sha1(f"blob {file_size}\0".encode("ascii"))
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _stream_download(
    url: str,
    dest: Path,
    timeout: int = 120,
    *,
    expected_sha256: str | None = None,
) -> Path:
    """Download an archive atomically and check its SHA-256 when one is pinned."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists():
        if expected_sha256 is None and dest.stat().st_size > 0:
            return dest
        if expected_sha256 is not None and _sha256_file(dest) == expected_sha256:
            return dest
        dest.unlink()

    tmp = dest.with_suffix(dest.suffix + ".part")
    existing = tmp.stat().st_size if tmp.exists() else 0
    headers = dict(HEADERS)
    if existing:
        headers["Range"] = f"bytes={existing}-"

    with requests.get(url, headers=headers, stream=True, timeout=timeout) as resp:
        if existing and resp.status_code == 416:
            resp.close()
            tmp.unlink(missing_ok=True)
            return _stream_download(url, dest, timeout, expected_sha256=expected_sha256)
        resp.raise_for_status()
        if existing and resp.status_code == 206:
            content_range = resp.headers.get("Content-Range", "")
            if not content_range.startswith(f"bytes {existing}-"):
                raise IOError(f"Unexpected Content-Range while resuming {url}: {content_range!r}")
            total = int(content_range.rsplit("/", 1)[1])
            mode = "ab"
        else:
            existing = 0
            total = int(resp.headers.get("Content-Length", 0) or 0)
            mode = "wb"
        with open(tmp, mode) as stream, tqdm(
            total=total if total > 0 else None,
            initial=existing,
            unit="B",
            unit_scale=True,
            desc=dest.name,
        ) as progress:
            for chunk in resp.iter_content(chunk_size=1024 * 256):
                if chunk:
                    stream.write(chunk)
                    progress.update(len(chunk))
    if total > 0 and tmp.stat().st_size != total:
        raise IOError(f"Incomplete download for {url}: expected {total} bytes, got {tmp.stat().st_size}")
    if expected_sha256 is not None and _sha256_file(tmp) != expected_sha256:
        tmp.unlink(missing_ok=True)
        raise IOError(f"SHA-256 mismatch for pinned archive {url}.")
    tmp.replace(dest)
    return dest


def _download_revision_archive(
    url: str,
    dest: Path,
    revision: str,
    *,
    expected_sha256: str | None,
    timeout: int = 120,
) -> str:
    """Bind an archive cache to its immutable revision and verify its bytes."""
    marker = dest.with_name(dest.name + ".source.json")
    if dest.is_file() and marker.is_file():
        try:
            cached = json.loads(marker.read_text(encoding="utf-8"))
            actual_sha = _sha256_file(dest)
            if (
                cached.get("revision") == revision
                and cached.get("sha256") == actual_sha
                and (expected_sha256 is None or actual_sha == expected_sha256)
            ):
                return actual_sha
        except (OSError, ValueError):
            pass
    dest.unlink(missing_ok=True)
    marker.unlink(missing_ok=True)
    _stream_download(url, dest, timeout, expected_sha256=expected_sha256)
    actual_sha = _sha256_file(dest)
    marker.write_text(
        json.dumps({"revision": revision, "sha256": actual_sha}, indent=2),
        encoding="utf-8",
    )
    return actual_sha


def _extract_safely(archive: Path, destination: Path, *, esc50_only: bool = False) -> None:
    destination.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(archive, "r") as zf:
        corrupt_member = zf.testzip()
        if corrupt_member is not None:
            raise zipfile.BadZipFile(f"Corrupt archive member: {corrupt_member}")
        total_size = sum(info.file_size for info in zf.infolist())
        if total_size > 4 * 1024**3:
            raise zipfile.BadZipFile("Archive exceeds the 4 GiB extraction safety limit.")
        root_resolved = destination.resolve()
        for member in zf.infolist():
            path = PurePosixPath(member.filename)
            if not path.parts or path.is_absolute() or ".." in path.parts:
                raise zipfile.BadZipFile(f"Unsafe archive path: {member.filename!r}")
            mode = member.external_attr >> 16
            if stat.S_ISLNK(mode):
                raise zipfile.BadZipFile(f"Symbolic links are not allowed in dataset archives: {member.filename!r}")
            if esc50_only:
                relative_parts = path.parts[1:]
                keep = (
                    relative_parts in (("LICENSE",), ("README.md",), ("meta", "esc50.csv"))
                    or (
                        len(relative_parts) == 2
                        and relative_parts[0] == "audio"
                        and relative_parts[1].lower().endswith(".wav")
                    )
                )
                if not keep:
                    continue
            target = destination.joinpath(*path.parts)
            if not target.resolve().is_relative_to(root_resolved):
                raise zipfile.BadZipFile(f"Archive member escapes extraction path: {member.filename!r}")
            zf.extract(member, destination)


def _tree_manifest(root: Path) -> dict[str, str]:
    return {
        str(path.relative_to(root).as_posix()): _sha256_file(path)
        for path in sorted(root.rglob("*"))
        if path.is_file() and path.name != ".dataset-source.json"
    }


def _write_tree_marker(root: Path, dataset: str, revision: str, archive_sha256: str) -> None:
    marker = {
        "dataset": dataset,
        "revision": revision,
        "archive_sha256": archive_sha256,
        "files": _tree_manifest(root),
    }
    (root / ".dataset-source.json").write_text(json.dumps(marker, indent=2), encoding="utf-8")


def _verify_tree_cache(root: Path, dataset: str, revision: str, archive_sha256: str) -> bool:
    marker_path = root / ".dataset-source.json"
    try:
        marker = json.loads(marker_path.read_text(encoding="utf-8"))
        if (
            marker.get("dataset") != dataset
            or marker.get("revision") != revision
            or marker.get("archive_sha256") != archive_sha256
            or marker.get("files") != _tree_manifest(root)
        ):
            return False
        return True
    except (OSError, ValueError, TypeError):
        return False


def download_esc50(raw_dir: Path) -> Path:
    """Download and validate the exact pinned ESC-50 archive and extracted cache."""
    revision = DATASET_REVISIONS["esc50"]
    archive_sha = DATASET_ARCHIVE_SHA256.get("esc50")
    cache_root = raw_dir / "esc50" / revision
    archive = raw_dir / "archives" / f"esc50-{revision}.zip"
    archive_sha = _download_revision_archive(
        ESC50_ZIP_URL,
        archive,
        revision,
        expected_sha256=archive_sha,
    )

    if not _verify_tree_cache(cache_root, "esc50", revision, archive_sha):
        shutil.rmtree(cache_root, ignore_errors=True)
        _extract_safely(archive, cache_root, esc50_only=True)
        repo_dirs = [
            path
            for path in cache_root.glob("ESC-50-*")
            if (path / "meta" / "esc50.csv").is_file()
            and len(list((path / "audio").glob("*.wav"))) == 2000
        ]
        if len(repo_dirs) != 1:
            raise RuntimeError("Pinned ESC-50 archive did not contain exactly 2,000 WAV files and metadata.")
        _write_tree_marker(cache_root, "esc50", revision, archive_sha)
    repo_dir = next(
        (path for path in cache_root.glob("ESC-50-*") if (path / "meta" / "esc50.csv").is_file()),
        None,
    )
    if repo_dir is None or len(list((repo_dir / "audio").glob("*.wav"))) != 2000:
        raise RuntimeError("Validated ESC-50 cache is incomplete.")
    return repo_dir


def download_ravdess(raw_dir: Path) -> Path:
    """Download and validate the exact pinned RAVDESS speech archive."""
    revision = DATASET_REVISIONS["ravdess_speech_mirror"]
    expected_archive_sha = DATASET_ARCHIVE_SHA256["ravdess_speech_mirror"]
    cache_root = raw_dir / "ravdess" / revision
    archive = raw_dir / "archives" / f"ravdess-speech-{revision}.zip"
    archive_sha = _download_revision_archive(
        RAVDESS_ZIP_URL,
        archive,
        revision,
        expected_sha256=expected_archive_sha,
    )

    if not _verify_tree_cache(cache_root, "ravdess_speech", revision, archive_sha):
        shutil.rmtree(cache_root, ignore_errors=True)
        _extract_safely(archive, cache_root)
        if len(list(cache_root.rglob("*.wav"))) != 1440:
            raise RuntimeError("Pinned RAVDESS archive did not contain exactly 1,440 speech WAV files.")
        _write_tree_marker(cache_root, "ravdess_speech", revision, archive_sha)
    if len(list(cache_root.rglob("*.wav"))) != 1440:
        raise RuntimeError("Validated RAVDESS cache is incomplete.")
    return cache_root


def _remote_file_identity(url: str, revision: str, timeout: int = 120) -> dict[str, Any]:
    """Read immutable Hugging Face commit and object identity before using any cache."""
    with requests.get(
        url,
        headers=HEADERS,
        stream=True,
        allow_redirects=False,
        timeout=timeout,
    ) as response:
        if response.status_code not in {200, 206, 301, 302, 303, 307, 308}:
            response.raise_for_status()
            raise IOError(f"Unexpected source response status {response.status_code} for {url}.")
        source_revision = response.headers.get("X-Repo-Commit")
        if source_revision != revision:
            raise IOError(f"Source revision mismatch for {url}: expected {revision}, got {source_revision!r}.")
        etag = response.headers.get("X-Linked-ETag") or response.headers.get("ETag", "")
        identity = etag.removeprefix("W/").strip('"').lower()
        if not (_SHA256_RE.fullmatch(identity) or _GIT_SHA1_RE.fullmatch(identity)):
            raise IOError(f"Pinned source did not provide a supported immutable object ID for {url}.")
        size_value = response.headers.get("X-Linked-Size") or response.headers.get("Content-Length")
        if size_value is None or not size_value.isdigit():
            raise IOError(f"Pinned source did not provide a valid content size for {url}.")
        return {
            "revision": source_revision,
            "object_id": identity,
            "object_kind": "sha256" if len(identity) == 64 else "git-sha1",
            "size": int(size_value),
            "location": (
                urljoin(url, response.headers["Location"])
                if response.headers.get("Location")
                else None
            ),
        }


def _content_matches_identity(path: Path, identity: dict[str, Any]) -> bool:
    if not path.is_file() or path.stat().st_size != identity["size"]:
        return False
    if identity["object_kind"] == "sha256":
        actual_object = _sha256_file(path)
    else:
        actual_object = _git_blob_sha1(path, identity["size"])
    return actual_object == identity["object_id"]


def _cached_pinned_file_is_valid(dest: Path, sidecar: Path, revision: str) -> bool:
    """Verify cached bytes against the immutable source identity recorded on fetch."""
    try:
        cached = json.loads(sidecar.read_text(encoding="utf-8"))
        identity = {
            key: cached[key]
            for key in ("revision", "object_id", "object_kind", "size")
        }
        if identity["revision"] != revision or identity["object_kind"] not in {"sha256", "git-sha1"}:
            return False
        valid_object_id = (
            _SHA256_RE.fullmatch(identity["object_id"])
            if identity["object_kind"] == "sha256"
            else _GIT_SHA1_RE.fullmatch(identity["object_id"])
        )
        if not valid_object_id or not isinstance(identity["size"], int):
            return False
        return (
            _content_matches_identity(dest, identity)
            and cached.get("sha256") == _sha256_file(dest)
        )
    except (OSError, KeyError, TypeError, ValueError):
        return False


def _legacy_revision_cache_path(dest: Path, revision: str) -> Path | None:
    """Locate the previous unscoped FSD cache for content-verified migration."""
    for revision_root in dest.parents:
        if revision_root.name == revision:
            return revision_root.parent / dest.relative_to(revision_root)
    return None


def _download_pinned_file(
    url: str,
    dest: Path,
    revision: str,
    *,
    max_bytes: int,
    timeout: int = 120,
) -> Path:
    """Verify source commit/object ID and cache bytes under that immutable revision."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    sidecar = dest.with_name(dest.name + ".source.json")
    if dest.is_file() and sidecar.is_file() and _cached_pinned_file_is_valid(dest, sidecar, revision):
        return dest

    identity = _remote_file_identity(url, revision, timeout=timeout)
    if identity["size"] > max_bytes:
        raise IOError(f"Pinned source object exceeds its size limit: {url}.")

    # Older releases stored FSD50K under the same dataset root without a
    # revision directory. Reuse those bytes only after checking the live
    # pinned source object ID obtained above.
    legacy_cache = _legacy_revision_cache_path(dest, revision)
    if (
        legacy_cache is not None
        and legacy_cache != dest
        and _content_matches_identity(legacy_cache, identity)
    ):
        dest.parent.mkdir(parents=True, exist_ok=True)
        migrated = dest.with_suffix(dest.suffix + ".part")
        shutil.copyfile(legacy_cache, migrated)
        migrated.replace(dest)
        sidecar.write_text(
            json.dumps(
                {
                    **{key: identity[key] for key in ("revision", "object_id", "object_kind", "size")},
                    "sha256": _sha256_file(dest),
                },
                indent=2,
            ),
            encoding="utf-8",
        )
        return dest
    dest.unlink(missing_ok=True)
    sidecar.unlink(missing_ok=True)

    url_to_fetch = identity["location"] or url
    with requests.get(url_to_fetch, headers=HEADERS, stream=True, timeout=timeout) as response:
        response.raise_for_status()
        tmp = dest.with_suffix(dest.suffix + ".part")
        tmp.unlink(missing_ok=True)
        raw_sha = hashlib.sha256()
        git_sha = hashlib.sha1(f"blob {identity['size']}\0".encode("ascii"))
        total = 0
        with tmp.open("wb") as stream:
            for chunk in response.iter_content(chunk_size=256 * 1024):
                if not chunk:
                    continue
                total += len(chunk)
                if total > max_bytes or total > identity["size"]:
                    raise IOError(f"Pinned source object exceeded its declared size: {url}.")
                stream.write(chunk)
                raw_sha.update(chunk)
                git_sha.update(chunk)
        expected = raw_sha.hexdigest() if identity["object_kind"] == "sha256" else git_sha.hexdigest()
        if total != identity["size"] or expected != identity["object_id"]:
            tmp.unlink(missing_ok=True)
            raise IOError(f"Pinned source checksum mismatch for {url}.")
        tmp.replace(dest)

    sidecar_payload = {
        **{key: identity[key] for key in ("revision", "object_id", "object_kind", "size")},
        "sha256": _sha256_file(dest),
    }
    sidecar_tmp = sidecar.with_suffix(sidecar.suffix + ".part")
    sidecar_tmp.write_text(json.dumps(sidecar_payload, indent=2), encoding="utf-8")
    sidecar_tmp.replace(sidecar)
    return dest


def _select_fsd50k_clips(split: str, fsd_dir: Path) -> list[tuple[str, str, str]]:
    """Select curated FSD50K clips matching target classes without confounders."""
    revision = DATASET_REVISIONS["fsd50k"]
    labels_dir = fsd_dir / "labels"
    csv_path = labels_dir / f"{split}.csv"
    url = f"{FSD50K_BASE_URL}/resolve/{revision}/labels/{split}.csv"
    _download_pinned_file(url, csv_path, revision, max_bytes=10 * 1024 * 1024)
    rows = list(csv.DictReader(io.StringIO(csv_path.read_text(encoding="utf-8"))))
    selected: list[tuple[str, str, str]] = []
    seen_fnames: set[str] = set()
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
        excluded: set[str] = rule["exclude"]  # type: ignore[assignment]
        cap = int(rule[cap_key])  # type: ignore[arg-type]
        count = 0
        for row in rows:
            fname = row["fname"].strip()
            if fname in seen_fnames:
                continue
            labels = {label.strip() for label in row["labels"].split(",")}
            if not (labels & req_any) or (req_all and not req_all.issubset(labels)):
                continue
            if labels & excluded:
                continue
            selected.append((fname, target_cls, row["labels"]))
            seen_fnames.add(fname)
            count += 1
            if count >= cap:
                break
    return selected


def _download_single_fsd_clip(split: str, fname: str, out_path: Path) -> bool:
    revision = DATASET_REVISIONS["fsd50k"]
    url = f"{FSD50K_BASE_URL}/resolve/{revision}/clips/{split}/{fname}.wav"
    for attempt in range(3):
        try:
            _download_pinned_file(
                url,
                out_path,
                revision,
                max_bytes=MAX_FSD50K_CLIP_BYTES,
                timeout=45,
            )
            return True
        except (requests.RequestException, OSError, ValueError):
            if attempt < 2:
                time.sleep(2**attempt)
    return False


def _load_fsd_clip_metadata(split: str, fsd_dir: Path) -> dict[str, dict[str, object]]:
    """Load and verify pinned per-clip rights and uploader metadata."""
    revision = DATASET_REVISIONS["fsd50k"]
    metadata_dir = fsd_dir / "metadata"
    metadata_path = metadata_dir / f"{split}_clips_info_FSD50K.json"
    url = f"{FSD50K_BASE_URL}/resolve/{revision}/metadata/{metadata_path.name}"
    _download_pinned_file(url, metadata_path, revision, max_bytes=100 * 1024 * 1024)
    payload = json.loads(metadata_path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError(f"Unexpected FSD50K {split} clip metadata format.")
    return {str(key): value for key, value in payload.items() if isinstance(value, dict)}


def download_fsd50k_curated(
    raw_dir: Path,
    max_workers: int = 12,
) -> tuple[Path, list[dict[str, str]]]:
    """Download revision-pinned FSD50K clips while retaining clip-level licenses."""
    revision = DATASET_REVISIONS["fsd50k"]
    fsd_dir = raw_dir / "fsd50k" / revision
    index_rows: list[dict[str, str]] = []
    tasks: list[tuple[str, str, Path]] = []

    for split in ("dev", "eval"):
        selected = _select_fsd50k_clips(split, fsd_dir)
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
                    "source_revision": revision,
                }
            )

    with ThreadPoolExecutor(max_workers=max_workers) as pool:
        futures = {
            pool.submit(_download_single_fsd_clip, split, fname, path): (split, fname)
            for split, fname, path in tasks
        }
        failed: list[tuple[str, str]] = []
        for future in tqdm(as_completed(futures), total=len(futures), desc="Verifying FSD50K clips"):
            if not future.result():
                failed.append(futures[future])
        if failed:
            sample = ", ".join(f"{split}/{fname}" for split, fname in failed[:10])
            raise RuntimeError(
                f"Failed to verify or download {len(failed)} selected FSD50K clips after retries: {sample}"
            )

    verified_rows: list[dict[str, str]] = []
    for row in index_rows:
        audio_path = Path(row["path"])
        sidecar = audio_path.with_name(audio_path.name + ".source.json")
        source_meta = json.loads(sidecar.read_text(encoding="utf-8"))
        row["source_sha256"] = str(source_meta["sha256"])
        verified_rows.append(row)

    manifest_csv = fsd_dir / "curated_index.csv"
    manifest_csv.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = [
        "split_source",
        "fname",
        "target_class",
        "raw_labels",
        "path",
        "license",
        "uploader",
        "title",
        "source_revision",
        "source_sha256",
    ]
    with manifest_csv.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(verified_rows)

    return fsd_dir, verified_rows


def download_all_datasets(raw_dir: Path) -> dict[str, Path]:
    """Download and verify ESC-50, RAVDESS, and curated FSD50K into raw_dir."""
    raw_dir.mkdir(parents=True, exist_ok=True)
    return {
        "esc50": download_esc50(raw_dir),
        "ravdess": download_ravdess(raw_dir),
        "fsd50k": download_fsd50k_curated(raw_dir)[0],
    }
