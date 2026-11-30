class DomainError(Exception):
    pass


class InvalidSourceUrl(DomainError):
    pass


class NoAdapterFound(DomainError):
    pass


class DiscoveryFailed(DomainError):
    pass


class JobNotFound(DomainError):
    pass


class SeasonNotFound(DomainError):
    pass


class NoFailedEpisodes(DomainError):
    pass


class JobCannotBeDismissed(DomainError):
    pass


class JobCannotBeCancelled(DomainError):
    pass


class SeriesNotFound(DomainError):
    pass


class EpisodeNotFound(DomainError):
    pass


class LibraryDeleteConflict(DomainError):
    pass


class DownloadCancelled(Exception):
    """Raised when a media download is aborted by user cancel."""