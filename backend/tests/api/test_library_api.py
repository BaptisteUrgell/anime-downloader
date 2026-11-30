from __future__ import annotations

import time
from pathlib import Path

from fastapi.testclient import TestClient

from anime_downloader.api.main import _status_for_domain_error, create_app
from anime_downloader.domain.errors import LibraryDeleteConflict
from anime_downloader.domain.model import Episode, EpisodeStatus, Season
from anime_downloader.infrastructure.adapter_registry import AdapterRegistry
from anime_downloader.infrastructure.http_downloader import FakeMediaDownloader
from anime_downloader.infrastructure.library_paths import (
    build_episode_path,
    season_folder_name,
    series_folder_name,
)
from tests.support.fake_season_adapter import FakeSeasonAdapter


def _app(tmp_path: Path):
    return create_app(
        tmp_path,
        registry=AdapterRegistry([FakeSeasonAdapter()]),
        downloader=FakeMediaDownloader(),
    )


def _poll_until(predicate, timeout: float = 5.0, interval: float = 0.02):
    deadline = time.monotonic() + timeout
    last_value = None
    while time.monotonic() < deadline:
        last_value = predicate()
        if last_value:
            return last_value
        time.sleep(interval)
    raise AssertionError(f"Condition not met within {timeout}s; last={last_value!r}")


def _complete_season_download(client: TestClient, url: str) -> dict:
    create_resp = client.post("/api/jobs", json={"url": url})
    assert create_resp.status_code in {200, 201}
    job_id = create_resp.json()["id"]

    def _done():
        res = client.get(f"/api/jobs/{job_id}")
        body = res.json()
        return body if body["status"] == "completed" else None

    _poll_until(_done)
    lib = client.get("/api/library").json()
    assert len(lib) == 1
    return lib[0]


def _seed_second_season(
    app,
    *,
    series_id: str,
    series_title: str,
    release_year: int,
) -> str:
    container = app.state.container
    library = container.library
    library_root = container.library_root
    season_id = "sea-2"
    library.upsert_season(Season(id=season_id, series_id=series_id, number=2))
    path = build_episode_path(
        library_root, series_title, release_year, 2, 1, "mp4"
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"x")
    library.upsert_episode(
        Episode(
            id="ep-s2",
            season_id=season_id,
            number=1,
            title="S2E1",
            status=EpisodeStatus.COMPLETED,
            source_url="https://fake.local/1",
            file_path=str(path),
        )
    )
    return season_id


def test_library_delete_conflict_maps_to_409() -> None:
    assert _status_for_domain_error(LibraryDeleteConflict("busy")) == 409


def test_delete_series_returns_204_clears_library_and_disk(tmp_path: Path) -> None:
    app = _app(tmp_path)
    with TestClient(app) as client:
        series = _complete_season_download(
            client, "https://fake.local/season/delete-me/1"
        )
        series_id = series["id"]
        series_dir = tmp_path / "library" / series_folder_name("delete-me", 2020)
        assert series_dir.is_dir()

        delete_resp = client.delete(f"/api/library/series/{series_id}")
        assert delete_resp.status_code == 204
        assert delete_resp.content == b""

        assert client.get("/api/library").json() == []
        assert not series_dir.exists()

        again = client.delete(f"/api/library/series/{series_id}")
        assert again.status_code == 404


def test_delete_season_returns_204_and_removes_season_only(tmp_path: Path) -> None:
    app = _app(tmp_path)
    with TestClient(app) as client:
        series = _complete_season_download(
            client, "https://fake.local/season/season-drop/1"
        )
        season_id = series["seasons"][0]["id"]
        series_id = series["id"]
        season_dir = (
            tmp_path
            / "library"
            / series_folder_name("season-drop", 2020)
            / season_folder_name(1)
        )
        assert season_dir.is_dir()

        other_season_id = _seed_second_season(
            app,
            series_id=series_id,
            series_title=series["title"],
            release_year=2020,
        )

        delete_resp = client.delete(f"/api/library/seasons/{season_id}")
        assert delete_resp.status_code == 204

        lib = client.get("/api/library").json()
        assert len(lib) == 1
        assert lib[0]["id"] == series_id
        assert {s["id"] for s in lib[0]["seasons"]} == {other_season_id}
        assert not season_dir.exists()

        again = client.delete(f"/api/library/seasons/{season_id}")
        assert again.status_code == 404


def test_delete_episode_returns_204_cascades_when_last_in_tree(
    tmp_path: Path,
) -> None:
    app = _app(tmp_path)
    with TestClient(app) as client:
        series = _complete_season_download(
            client, "https://fake.local/season/ep-drop/1"
        )
        episodes = series["seasons"][0]["episodes"]
        ep1 = episodes[0]
        ep1_path = Path(ep1["file_path"])
        assert ep1_path.is_file()

        delete_resp = client.delete(f"/api/library/episodes/{ep1['id']}")
        assert delete_resp.status_code == 204
        assert not ep1_path.is_file()

        lib = client.get("/api/library").json()
        remaining = lib[0]["seasons"][0]["episodes"]
        assert len(remaining) == 2
        assert {e["number"] for e in remaining} == {2, 3}

        for ep in remaining:
            rm = client.delete(f"/api/library/episodes/{ep['id']}")
            assert rm.status_code == 204

        assert client.get("/api/library").json() == []
        series_dir = tmp_path / "library" / series_folder_name("ep-drop", 2020)
        assert not series_dir.exists()

        again = client.delete(f"/api/library/episodes/{ep1['id']}")
        assert again.status_code == 404