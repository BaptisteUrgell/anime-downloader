from typing import Annotated

from fastapi import APIRouter, Depends, Response, status

from anime_downloader.api.deps import (
    get_job_repository,
    get_library_disk,
    get_library_repository,
    get_worker,
)
from anime_downloader.api.schemas import ErrorResponse, LibrarySeriesResponse
from anime_downloader.application.delete_library import (
    delete_episode,
    delete_season,
    delete_series,
)
from anime_downloader.application.list_library import list_library
from anime_downloader.domain.ports import JobRepository, LibraryDisk, LibraryRepository
from anime_downloader.infrastructure.worker import DownloadWorker

router = APIRouter(prefix="/api/library", tags=["library"])


@router.get(
    "",
    response_model=list[LibrarySeriesResponse],
    operation_id="listLibrary",
)
def list_library_endpoint(
    library: Annotated[LibraryRepository, Depends(get_library_repository)],
) -> list[LibrarySeriesResponse]:
    return [
        LibrarySeriesResponse.model_validate(series)
        for series in list_library(library)
    ]


@router.delete(
    "/series/{id}",
    status_code=status.HTTP_204_NO_CONTENT,
    operation_id="deleteSeries",
    responses={
        404: {"model": ErrorResponse},
        409: {"model": ErrorResponse},
    },
)
def delete_series_endpoint(
    id: str,
    library: Annotated[LibraryRepository, Depends(get_library_repository)],
    jobs: Annotated[JobRepository, Depends(get_job_repository)],
    worker: Annotated[DownloadWorker, Depends(get_worker)],
    disk: Annotated[LibraryDisk, Depends(get_library_disk)],
) -> Response:
    delete_series(
        id,
        library=library,
        jobs=jobs,
        worker=worker,
        disk=disk,
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.delete(
    "/seasons/{id}",
    status_code=status.HTTP_204_NO_CONTENT,
    operation_id="deleteSeason",
    responses={
        404: {"model": ErrorResponse},
        409: {"model": ErrorResponse},
    },
)
def delete_season_endpoint(
    id: str,
    library: Annotated[LibraryRepository, Depends(get_library_repository)],
    jobs: Annotated[JobRepository, Depends(get_job_repository)],
    worker: Annotated[DownloadWorker, Depends(get_worker)],
    disk: Annotated[LibraryDisk, Depends(get_library_disk)],
) -> Response:
    delete_season(
        id,
        library=library,
        jobs=jobs,
        worker=worker,
        disk=disk,
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.delete(
    "/episodes/{id}",
    status_code=status.HTTP_204_NO_CONTENT,
    operation_id="deleteEpisode",
    responses={
        404: {"model": ErrorResponse},
        409: {"model": ErrorResponse},
    },
)
def delete_episode_endpoint(
    id: str,
    library: Annotated[LibraryRepository, Depends(get_library_repository)],
    jobs: Annotated[JobRepository, Depends(get_job_repository)],
    worker: Annotated[DownloadWorker, Depends(get_worker)],
    disk: Annotated[LibraryDisk, Depends(get_library_disk)],
) -> Response:
    delete_episode(
        id,
        library=library,
        jobs=jobs,
        worker=worker,
        disk=disk,
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)