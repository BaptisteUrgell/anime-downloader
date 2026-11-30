from __future__ import annotations

from pathlib import Path

from anime_downloader.infrastructure.library_fs import rmtree_if_exists, unlink_if_exists
from anime_downloader.infrastructure.library_paths import (
    season_folder_name,
    series_folder_name,
)


class FsLibraryDisk:
    def __init__(self, library_root: Path) -> None:
        self._library_root = library_root

    def delete_episode_file(self, path: str) -> None:
        unlink_if_exists(Path(path))

    def delete_series_directory(
        self, title: str, release_year: int | None
    ) -> None:
        series_dir = self._library_root / series_folder_name(title, release_year)
        rmtree_if_exists(series_dir)

    def delete_season_directory(
        self, title: str, release_year: int | None, season_number: int
    ) -> None:
        season_dir = (
            self._library_root
            / series_folder_name(title, release_year)
            / season_folder_name(season_number)
        )
        rmtree_if_exists(season_dir)