import { useEffect, useRef, useState, type ReactNode } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { ChevronDown, CircleAlert, Trash2 } from 'lucide-react';

import { formatApiError } from '@/api/errors';
import {
  deleteEpisodeMutation,
  deleteSeasonMutation,
  deleteSeriesMutation,
  listLibraryOptions,
  listLibraryQueryKey,
  listJobsQueryKey,
} from '@/api/client/@tanstack/react-query.gen';
import type { EpisodeStatus, LibrarySeriesResponse } from '@/api/client';
import { ConfirmDeleteDialog } from '@/components/ConfirmDeleteDialog';
import { StatusBadge, type StatusBadgeKind } from '@/components/StatusBadge';
import { Button } from '@/components/ui/button';
import { formatSeasonLabel } from '@/lib/seasonLabel';
import { cn } from 'cn';

function titleInitials(title: string): string {
  const words = title.trim().split(/\s+/).filter(Boolean);
  if (words.length === 0) {
    return '?';
  }
  if (words.length === 1) {
    return words[0].slice(0, 2).toUpperCase();
  }
  return (words[0][0] + words[1][0]).toUpperCase();
}

function countEpisodesOnDisk(seriesList: LibrarySeriesResponse[]): number {
  let count = 0;
  for (const series of seriesList) {
    for (const season of series.seasons) {
      for (const ep of season.episodes) {
        if (ep.status === 'completed') {
          count += 1;
        }
      }
    }
  }
  return count;
}

function episodeStatusBadge(
  status: EpisodeStatus,
): { kind: StatusBadgeKind; label?: string } {
  switch (status) {
    case 'downloading':
      return { kind: 'running', label: 'Téléchargement…' };
    case 'pending':
      return { kind: 'waiting' };
    case 'completed':
      return { kind: 'done', label: 'Téléchargé' };
    case 'failed':
      return { kind: 'failed' };
    case 'skipped':
      return { kind: 'skipped' };
    default: {
      const exhaustiveCheck: never = status;
      return exhaustiveCheck;
    }
  }
}

function seriesActivityBadge(
  series: LibrarySeriesResponse,
): { kind: StatusBadgeKind; label?: string } | null {
  let hasDownloading = false;
  let hasFailed = false;
  for (const season of series.seasons) {
    for (const ep of season.episodes) {
      if (ep.status === 'downloading') {
        hasDownloading = true;
      }
      if (ep.status === 'failed') {
        hasFailed = true;
      }
    }
  }
  if (hasDownloading) {
    return { kind: 'running', label: 'En cours' };
  }
  if (hasFailed) {
    return { kind: 'failed' };
  }
  return null;
}

function seriesEpisodeCount(series: LibrarySeriesResponse): number {
  return series.seasons.reduce((sum, season) => sum + season.episodes.length, 0);
}

type PendingDelete =
  | null
  | {
      kind: 'series' | 'season' | 'episode'
      id: string
      title: string
      description: string
    }

function ErrorStrip({ children }: { children: ReactNode }) {
  return (
    <div
      role="alert"
      className="flex items-start gap-2.5 rounded-md bg-ad-err-bg px-3.5 py-3 text-sm leading-snug text-ad-err-fg"
    >
      <CircleAlert className="mt-0.5 size-4 shrink-0 text-ad-err-fg" aria-hidden />
      <span className="min-w-0 flex-1">{children}</span>
    </div>
  );
}

export function LibraryPanel() {
  const queryClient = useQueryClient();
  const libraryQuery = useQuery({
    ...listLibraryOptions(),
    refetchInterval: 4000,
  });

  const seriesList: LibrarySeriesResponse[] = libraryQuery.data ?? [];
  const [openIds, setOpenIds] = useState<Record<string, boolean>>({});
  const [openSeasonIds, setOpenSeasonIds] = useState<Record<string, boolean>>({});
  const [deleteError, setDeleteError] = useState<string | null>(null);
  const [pendingDelete, setPendingDelete] = useState<PendingDelete>(null);
  const didInitOpen = useRef(false);

  useEffect(() => {
    if (didInitOpen.current || seriesList.length === 0) {
      return;
    }
    didInitOpen.current = true;
    const firstSeries = seriesList[0];
    setOpenIds({ [firstSeries.id]: true });
    if (firstSeries.seasons.length > 0) {
      setOpenSeasonIds({ [firstSeries.seasons[0].id]: true });
    }
  }, [seriesList]);

  const invalidateLibraryAndJobs = async () => {
    await Promise.all([
      queryClient.invalidateQueries({ queryKey: listLibraryQueryKey() }),
      queryClient.invalidateQueries({ queryKey: listJobsQueryKey() }),
    ]);
  };

  const deleteSeriesMut = useMutation({
    ...deleteSeriesMutation(),
    onSuccess: async () => {
      setDeleteError(null);
      await invalidateLibraryAndJobs();
    },
    onError: (error) => {
      setDeleteError(formatApiError(error, 'Impossible de supprimer la série.'));
    },
  });

  const deleteSeasonMut = useMutation({
    ...deleteSeasonMutation(),
    onSuccess: async () => {
      setDeleteError(null);
      await invalidateLibraryAndJobs();
    },
    onError: (error) => {
      setDeleteError(formatApiError(error, 'Impossible de supprimer la saison.'));
    },
  });

  const deleteEpisodeMut = useMutation({
    ...deleteEpisodeMutation(),
    onSuccess: async () => {
      setDeleteError(null);
      await invalidateLibraryAndJobs();
    },
    onError: (error) => {
      setDeleteError(formatApiError(error, "Impossible de supprimer l'épisode."));
    },
  });

  const deleteBusy =
    deleteSeriesMut.isPending ||
    deleteSeasonMut.isPending ||
    deleteEpisodeMut.isPending;

  const confirmPendingDelete = () => {
    if (!pendingDelete) return;
    switch (pendingDelete.kind) {
      case 'series':
        deleteSeriesMut.mutate(
          { path: { id: pendingDelete.id } },
          { onSettled: () => setPendingDelete(null) },
        );
        break;
      case 'season':
        deleteSeasonMut.mutate(
          { path: { id: pendingDelete.id } },
          { onSettled: () => setPendingDelete(null) },
        );
        break;
      case 'episode':
        deleteEpisodeMut.mutate(
          { path: { id: pendingDelete.id } },
          { onSettled: () => setPendingDelete(null) },
        );
        break;
      default: {
        const exhaustiveCheck: never = pendingDelete.kind;
        return exhaustiveCheck;
      }
    }
  };

  const episodesOnDisk = countEpisodesOnDisk(seriesList);

  const toggleSeries = (series: LibrarySeriesResponse) => {
    setOpenIds((prev) => {
      const nextOpen = !prev[series.id];
      if (nextOpen) {
        const seasonIds = series.seasons.map((s) => s.id);
        setOpenSeasonIds((seasonPrev) => {
          const hasAnyKey = seasonIds.some((sid) => sid in seasonPrev);
          if (!hasAnyKey && series.seasons[0]) {
            return { ...seasonPrev, [series.seasons[0].id]: true };
          }
          return seasonPrev;
        });
      }
      return { ...prev, [series.id]: nextOpen };
    });
  };

  const toggleSeason = (seasonId: string) => {
    setOpenSeasonIds((prev) => ({ ...prev, [seasonId]: !prev[seasonId] }));
  };

  return (
    <section className="rounded-[7px] border border-border ad-glass">
      <header className="border-b border-border px-5 py-4">
        <h2 className="font-display text-lg font-bold tracking-tight text-foreground">
          Bibliothèque
        </h2>
        <p className="mt-0.5 text-sm text-ad-muted">
          {seriesList.length === 0
            ? 'Aucune série'
            : `${seriesList.length} série${seriesList.length > 1 ? 's' : ''} · ${episodesOnDisk} épisode${episodesOnDisk > 1 ? 's' : ''} sur disque`}
        </p>
      </header>

      <div className="space-y-2 px-5 py-4">
        {libraryQuery.isLoading && (
          <p className="text-sm text-ad-muted">Chargement de la bibliothèque…</p>
        )}

        {libraryQuery.isError && (
          <p className="text-sm text-ad-err-fg">Impossible de charger la bibliothèque.</p>
        )}

        {deleteError ? <ErrorStrip>{deleteError}</ErrorStrip> : null}

        {!libraryQuery.isLoading && !libraryQuery.isError && seriesList.length === 0 && (
          <div className="rounded-md border border-dashed border-border bg-ad-inset/40 px-4 py-8 text-center text-sm text-ad-muted">
            Aucune série dans la bibliothèque.
          </div>
        )}

        {seriesList.length > 0 ? (
          <ul className="space-y-2">
            {seriesList.map((series) => {
              const isOpen = openIds[series.id] ?? false;
              const activityBadge = seriesActivityBadge(series);
              const episodeCount = seriesEpisodeCount(series);
              const seasonCount = series.seasons.length;

              return (
                <li
                  key={series.id}
                  className="overflow-hidden rounded-md border border-border bg-card"
                >
                  <div className="flex items-center gap-0.5">
                    <button
                      type="button"
                      className="flex min-w-0 flex-1 items-center gap-3 px-3 py-3 text-left transition-colors hover:bg-ad-inset/50"
                      aria-expanded={isOpen}
                      onClick={() => toggleSeries(series)}
                    >
                      <span
                        className="flex size-11 shrink-0 items-center justify-center rounded-md bg-ad-tile text-sm font-semibold text-primary-foreground"
                        aria-hidden
                      >
                        {titleInitials(series.title)}
                      </span>
                      <span className="min-w-0 flex-1">
                        <span className="block truncate font-medium text-foreground">
                          {series.title}
                        </span>
                        <span className="mt-0.5 block text-xs text-ad-muted">
                          {seasonCount} saison{seasonCount > 1 ? 's' : ''} · {episodeCount}{' '}
                          épisode{episodeCount > 1 ? 's' : ''}
                        </span>
                      </span>
                      {activityBadge ? (
                        <StatusBadge
                          kind={activityBadge.kind}
                          label={activityBadge.label}
                          className="hidden sm:inline-flex"
                        />
                      ) : null}
                      <ChevronDown
                        className={cn(
                          'size-4 shrink-0 text-ad-muted transition-transform',
                          isOpen && 'rotate-180',
                        )}
                        aria-hidden
                      />
                    </button>
                    <Button
                      type="button"
                      variant="ghost"
                      size="icon-xs"
                      className="mr-2 shrink-0 text-ad-muted hover:text-foreground"
                      disabled={deleteBusy}
                      aria-label={`Supprimer ${series.title}`}
                      onClick={(e) => {
                        e.stopPropagation();
                        setPendingDelete({
                          kind: 'series',
                          id: series.id,
                          title: 'Supprimer la série ?',
                          description: `Supprimer « ${series.title} » et tous ses fichiers ?`,
                        });
                      }}
                    >
                      <Trash2 className="size-3.5" aria-hidden />
                    </Button>
                  </div>

                  {isOpen ? (
                    <div className="border-t border-border px-3 pb-3 pt-2">
                      {series.seasons.map((season) => {
                        const seasonOpen = openSeasonIds[season.id] ?? false;
                        const seasonLabel = formatSeasonLabel(season.number);

                        return (
                          <div key={season.id} className="py-2 first:pt-1">
                            <div className="mb-2 flex items-center gap-0.5">
                              <button
                                type="button"
                                className="flex min-w-0 flex-1 items-center gap-1.5 rounded-sm px-1 py-1 text-left transition-colors hover:bg-ad-inset/40"
                                aria-expanded={seasonOpen}
                                onClick={() => toggleSeason(season.id)}
                              >
                                <ChevronDown
                                  className={cn(
                                    'size-3.5 shrink-0 text-ad-muted transition-transform',
                                    seasonOpen && 'rotate-180',
                                  )}
                                  aria-hidden
                                />
                                <span className="text-xs font-medium uppercase tracking-wide text-ad-muted">
                                  Saison {seasonLabel}
                                </span>
                              </button>
                              <Button
                                type="button"
                                variant="ghost"
                                size="icon-xs"
                                className="shrink-0 text-ad-muted hover:text-foreground"
                                disabled={deleteBusy}
                                aria-label={`Supprimer la saison ${seasonLabel}`}
                                onClick={(e) => {
                                  e.stopPropagation();
                                  setPendingDelete({
                                    kind: 'season',
                                    id: season.id,
                                    title: 'Supprimer la saison ?',
                                    description: `Supprimer la saison ${seasonLabel} et ses épisodes ?`,
                                  });
                                }}
                              >
                                <Trash2 className="size-3" aria-hidden />
                              </Button>
                            </div>
                            {seasonOpen ? (
                              <ul className="space-y-1">
                                {season.episodes.map((ep) => {
                                  const badge = episodeStatusBadge(ep.status);
                                  return (
                                    <li
                                      key={ep.id}
                                      className="grid grid-cols-[64px_1fr_auto_auto] items-start gap-x-2 gap-y-0.5 rounded-sm px-1 py-1.5 text-sm hover:bg-ad-inset/40"
                                    >
                                      <span className="font-mono text-xs text-ad-muted">
                                        {String(ep.number).padStart(2, '0')}
                                      </span>
                                      <div className="min-w-0">
                                        <span className="text-foreground">
                                          {ep.title ? ep.title : `Épisode ${ep.number}`}
                                        </span>
                                        {ep.file_path ? (
                                          <p
                                            className="mt-0.5 truncate font-mono text-xs text-ad-muted"
                                            title={ep.file_path}
                                          >
                                            {ep.file_path}
                                          </p>
                                        ) : null}
                                        {ep.error_message ? (
                                          <p className="mt-0.5 text-xs text-ad-err-fg">
                                            {ep.error_message}
                                          </p>
                                        ) : null}
                                      </div>
                                      <StatusBadge kind={badge.kind} label={badge.label} />
                                      <Button
                                        type="button"
                                        variant="ghost"
                                        size="icon-xs"
                                        className="text-ad-muted hover:text-foreground"
                                        disabled={deleteBusy}
                                        aria-label={`Supprimer l'épisode ${ep.number}`}
                                        onClick={(e) => {
                                          e.stopPropagation();
                                          setPendingDelete({
                                            kind: 'episode',
                                            id: ep.id,
                                            title: "Supprimer l'épisode ?",
                                            description: `Supprimer l'épisode ${ep.number} ?`,
                                          });
                                        }}
                                      >
                                        <Trash2 className="size-3" aria-hidden />
                                      </Button>
                                    </li>
                                  );
                                })}
                              </ul>
                            ) : null}
                          </div>
                        );
                      })}
                    </div>
                  ) : null}
                </li>
              );
            })}
          </ul>
        ) : null}
      </div>

      <ConfirmDeleteDialog
        open={pendingDelete != null}
        onOpenChange={(open) => {
          if (!open && !deleteBusy) setPendingDelete(null);
        }}
        title={pendingDelete?.title ?? ''}
        description={pendingDelete?.description ?? ''}
        busy={deleteBusy}
        onConfirm={confirmPendingDelete}
      />
    </section>
  );
}