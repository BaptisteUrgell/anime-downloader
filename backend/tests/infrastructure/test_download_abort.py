from __future__ import annotations

from pathlib import Path

import pytest

from anime_downloader.domain.errors import DownloadCancelled
from anime_downloader.domain.model import MediaLocator
from anime_downloader.infrastructure.http_downloader import (
    FakeMediaDownloader,
    HttpMediaDownloader,
)


def test_fake_downloader_respects_should_abort(tmp_path: Path) -> None:
    dest = tmp_path / "ep.mp4"
    with pytest.raises(DownloadCancelled):
        FakeMediaDownloader().download(
            MediaLocator(url="https://example/x"),
            str(dest),
            should_abort=lambda: True,
        )
    assert not dest.exists()


def test_http_downloader_aborts_between_chunks(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    dest = tmp_path / "ep.mp4"
    chunks = [b"aaa", b"bbb", b"ccc"]

    class FakeResp:
        headers = {"Content-Length": str(sum(len(c) for c in chunks))}

        def read(self, n: int = -1) -> bytes:
            if chunks:
                return chunks.pop(0)
            return b""

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return None

    monkeypatch.setattr(
        "anime_downloader.infrastructure.http_downloader.urlopen",
        lambda *a, **k: FakeResp(),
    )
    calls = {"n": 0}

    def should_abort() -> bool:
        calls["n"] += 1
        return calls["n"] >= 2

    with pytest.raises(DownloadCancelled):
        HttpMediaDownloader().download(
            MediaLocator(url="https://example/video.mp4"),
            str(dest),
            should_abort=should_abort,
        )
    assert not dest.exists()
    assert not dest.with_name(f".{dest.name}.part").exists()


def test_ytdlp_downloader_aborts_from_progress_hook(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from anime_downloader.infrastructure.yt_dlp_downloader import YtDlpMediaDownloader

    class FakeYDL:
        def __init__(self, options: dict) -> None:
            self.options = options

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return None

        def download(self, urls: list[str]) -> None:
            hooks = self.options.get("progress_hooks") or []
            for hook in hooks:
                hook({"status": "downloading", "downloaded_bytes": 1, "total_bytes": 100})
            raise AssertionError("should have aborted via hook")

    monkeypatch.setattr(
        "anime_downloader.infrastructure.yt_dlp_downloader.yt_dlp.YoutubeDL",
        FakeYDL,
    )
    dest = tmp_path / "out.mp4"
    with pytest.raises(DownloadCancelled):
        YtDlpMediaDownloader().download(
            MediaLocator(url="https://cdn.example/ep.m3u8"),
            str(dest),
            should_abort=lambda: True,
        )