"""Tests for restart-safe dataset download behavior."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Iterator

import pytest

from hushguard_ai.datasets import downloader


class _PartialResponse:
    status_code = 206

    def __init__(self, remaining: bytes, offset: int, total: int) -> None:
        self.remaining = remaining
        self.headers = {
            "Content-Range": f"bytes {offset}-{total - 1}/{total}",
            "Content-Length": str(len(remaining)),
        }

    def __enter__(self) -> _PartialResponse:
        return self

    def __exit__(self, *args: object) -> None:
        return None

    def raise_for_status(self) -> None:
        return None

    def iter_content(self, chunk_size: int) -> Iterator[bytes]:
        yield self.remaining


class _PinnedResponse:
    def __init__(self, status_code: int, headers: dict[str, str], content: bytes = b"") -> None:
        self.status_code = status_code
        self.headers = headers
        self.content = content

    def __enter__(self) -> _PinnedResponse:
        return self

    def __exit__(self, *args: object) -> None:
        return None

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            raise IOError(f"HTTP {self.status_code}")

    def iter_content(self, chunk_size: int) -> Iterator[bytes]:
        yield self.content


def test_stream_download_resumes_partial_file(tmp_path: Path, monkeypatch) -> None:
    url = "https://example.test/dataset.bin"
    destination = tmp_path / "dataset.bin"
    partial = destination.with_suffix(destination.suffix + ".part")
    content = b"complete-content"
    prefix = content[:9]
    partial.write_bytes(prefix)
    response = _PartialResponse(content[len(prefix) :], len(prefix), len(content))

    def fake_get(requested_url: str, *, headers: dict[str, str], stream: bool, timeout: int):
        assert requested_url == url
        assert headers["Range"] == f"bytes={len(prefix)}-"
        assert stream is True
        return response

    monkeypatch.setattr(downloader.requests, "get", fake_get)

    result = downloader._stream_download(url, destination)

    assert result == destination
    assert destination.read_bytes() == content
    assert not partial.exists()


def test_fsd_cache_is_checked_against_pinned_commit_and_object_id(
    tmp_path: Path, monkeypatch
) -> None:
    url = "https://huggingface.co/datasets/example/resolve/revision/clips/dev/clip.wav"
    revision = "a" * 40
    content = b"pinned-audio-content"
    object_id = hashlib.sha256(content).hexdigest()
    destination = tmp_path / "clip.wav"
    calls: list[str] = []

    def fake_get(requested_url: str, *, headers: dict[str, str], stream: bool, timeout: int,
                 allow_redirects: bool = True):
        calls.append(requested_url)
        if not allow_redirects:
            assert requested_url == url
            return _PinnedResponse(
                302,
                {
                    "X-Repo-Commit": revision,
                    "X-Linked-ETag": f'"{object_id}"',
                    "X-Linked-Size": str(len(content)),
                    "Location": "/api/resolve-cache/clip.wav",
                },
            )
        assert requested_url == "https://huggingface.co/api/resolve-cache/clip.wav"
        return _PinnedResponse(200, {}, content)

    monkeypatch.setattr(downloader.requests, "get", fake_get)

    downloader._download_pinned_file(url, destination, revision, max_bytes=1024)
    assert destination.read_bytes() == content
    sidecar = json.loads(destination.with_name("clip.wav.source.json").read_text())
    assert sidecar["revision"] == revision
    assert sidecar["object_id"] == object_id
    call_count = len(calls)
    downloader._download_pinned_file(url, destination, revision, max_bytes=1024)
    assert len(calls) == call_count  # Revision-bound, content-verified cache needs no refetch.

    # Corrupt or stale bytes must be fetched again and restored from the pinned source.
    destination.write_bytes(b"stale-cache")
    downloader._download_pinned_file(url, destination, revision, max_bytes=1024)
    assert destination.read_bytes() == content
    assert calls.count("https://huggingface.co/api/resolve-cache/clip.wav") == 2


def test_fsd_cache_rejects_mismatched_source_revision(tmp_path: Path, monkeypatch) -> None:
    url = "https://huggingface.co/datasets/example/resolve/revision/labels/dev.csv"

    def fake_get(requested_url: str, **kwargs):
        return _PinnedResponse(
            302,
            {
                "X-Repo-Commit": "b" * 40,
                "X-Linked-ETag": '"' + ("a" * 40) + '"',
                "X-Linked-Size": "10",
                "Location": "https://cdn.example/labels.csv",
            },
        )

    monkeypatch.setattr(downloader.requests, "get", fake_get)
    with pytest.raises(IOError, match="revision mismatch"):
        downloader._download_pinned_file(url, tmp_path / "dev.csv", "a" * 40, max_bytes=1024)


def test_fsd_clip_size_limit_is_checked_before_download(tmp_path: Path, monkeypatch) -> None:
    revision = "a" * 40
    url = f"https://huggingface.co/datasets/example/resolve/{revision}/clips/dev/large.wav"

    def fake_get(requested_url: str, **kwargs):
        return _PinnedResponse(
            302,
            {
                "X-Repo-Commit": revision,
                "X-Linked-ETag": "a" * 64,
                "X-Linked-Size": "2048",
                "Location": "/api/resolve-cache/large.wav",
            },
        )

    monkeypatch.setattr(downloader.requests, "get", fake_get)
    with pytest.raises(IOError, match="exceeds its size limit"):
        downloader._download_pinned_file(url, tmp_path / "large.wav", revision, max_bytes=1024)


def test_unscoped_fsd_cache_migrates_only_when_pinned_object_matches(
    tmp_path: Path, monkeypatch
) -> None:
    revision = "a" * 40
    content = b"pinned-existing-content"
    object_id = hashlib.sha256(content).hexdigest()
    legacy = tmp_path / "fsd50k" / "labels" / "dev.csv"
    legacy.parent.mkdir(parents=True)
    legacy.write_bytes(content)
    destination = tmp_path / "fsd50k" / revision / "labels" / "dev.csv"
    url = f"https://huggingface.co/datasets/example/resolve/{revision}/labels/dev.csv"

    def fake_get(requested_url: str, *, headers: dict[str, str], stream: bool, timeout: int,
                 allow_redirects: bool = True):
        assert requested_url == url
        assert allow_redirects is False
        return _PinnedResponse(
            302,
            {
                "X-Repo-Commit": revision,
                "X-Linked-ETag": object_id,
                "X-Linked-Size": str(len(content)),
                "Location": "https://cdn.example/dev.csv",
            },
        )

    monkeypatch.setattr(downloader.requests, "get", fake_get)
    downloader._download_pinned_file(url, destination, revision, max_bytes=1024)

    assert destination.read_bytes() == content
    sidecar = json.loads(destination.with_name("dev.csv.source.json").read_text())
    assert sidecar["revision"] == revision
    assert sidecar["sha256"] == hashlib.sha256(content).hexdigest()


def test_revision_archive_cache_rejects_corrupted_archive(tmp_path: Path, monkeypatch) -> None:
    revision = "a" * 40
    destination = tmp_path / "dataset.zip"
    marker = destination.with_name(destination.name + ".source.json")
    destination.write_bytes(b"corrupted-cache")
    marker.write_text(json.dumps({"revision": revision, "sha256": "0" * 64}))
    replacement = b"verified-archive-bytes"
    expected = hashlib.sha256(replacement).hexdigest()

    def fake_stream(url: str, dest: Path, timeout: int, *, expected_sha256: str | None):
        assert expected_sha256 == expected
        dest.write_bytes(replacement)
        return dest

    monkeypatch.setattr(downloader, "_stream_download", fake_stream)
    actual = downloader._download_revision_archive(
        "https://example.test/archive.zip",
        destination,
        revision,
        expected_sha256=expected,
    )

    assert actual == expected
    assert destination.read_bytes() == replacement
    assert json.loads(marker.read_text())["revision"] == revision
