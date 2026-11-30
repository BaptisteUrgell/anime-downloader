export type SupportedAdapter = {
  id: string;
  name: string;
  exampleUrl: string;
};

/** Keep in sync with README / backend AdapterRegistry. */
export const supportedAdapters: SupportedAdapter[] = [
  {
    id: 'anime-sama',
    name: 'Anime-Sama',
    exampleUrl:
      'https://anime-sama.to/catalogue/hells-paradise/saison1/vostfr/',
  },
];