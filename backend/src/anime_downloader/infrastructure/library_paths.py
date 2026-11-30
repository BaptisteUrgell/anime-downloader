from __future__ import annotations

from pathlib import Path

KAI_SEASON_NUMBER = -1


def sanitize_segment(value: str) -> str:
    cleaned = value.replace("/", "_").replace("\\", "_").replace("\x00", "").strip()
    if cleaned in {"", ".", ".."}:
        return "_"
    return cleaned


def series_folder_name(series_title: str, release_year: int | None) -> str:
    year_label = str(release_year) if release_year is not None else "Unknown"
    return sanitize_segment(f"{series_title} ({year_label})")


def _season_tag(season_number: int) -> str:
    if season_number == KAI_SEASON_NUMBER:
        return "kai"
    if season_number < 1:
        raise ValueError(f"Invalid season_number: {season_number!r}")
    return f"{season_number:02d}"


def season_folder_name(season_number: int) -> str:
    return f"Season {_season_tag(season_number)}"


def episode_filename(
    series_title: str, season_number: int, episode_number: int, ext: str
) -> str:
    safe_title = sanitize_segment(series_title)
    safe_ext = sanitize_segment(ext.lstrip("."))
    return f"{safe_title} S{_season_tag(season_number)}E{episode_number:02d}.{safe_ext}"


def build_episode_path(
    library_root: Path,
    series_title: str,
    release_year: int | None,
    season_number: int,
    episode_number: int,
    ext: str,
) -> Path:
    return (
        library_root
        / series_folder_name(series_title, release_year)
        / season_folder_name(season_number)
        / episode_filename(series_title, season_number, episode_number, ext)
    )