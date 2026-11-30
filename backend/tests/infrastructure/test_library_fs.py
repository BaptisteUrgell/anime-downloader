from __future__ import annotations

from pathlib import Path

from anime_downloader.infrastructure.library_fs import rmtree_if_exists, unlink_if_exists


def test_unlink_and_rmtree_idempotent(tmp_path: Path) -> None:
    f = tmp_path / "a.mp4"
    f.write_text("x")
    unlink_if_exists(f)
    unlink_if_exists(f)  # idempotent
    d = tmp_path / "Show (2020)" / "Season 01"
    d.mkdir(parents=True)
    (d / "ep.mp4").write_text("x")
    rmtree_if_exists(tmp_path / "Show (2020)")
    rmtree_if_exists(tmp_path / "Show (2020)")
    assert not (tmp_path / "Show (2020)").exists()