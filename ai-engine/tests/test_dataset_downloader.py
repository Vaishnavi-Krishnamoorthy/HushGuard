"""Tests for restart-safe dataset download behavior."""

from __future__ import annotations

from pathlib import Path
from typing import Iterator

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
