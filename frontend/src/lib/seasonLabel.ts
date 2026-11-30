const KAI_SEASON_NUMBER = -1;

export function formatSeasonLabel(seasonNumber: number): string {
  if (seasonNumber === KAI_SEASON_NUMBER) {
    return 'kai';
  }
  return String(seasonNumber);
}