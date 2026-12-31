const DEFAULT_RANKING = {
  version: 1,
  source_priority: ["official", "local", "unofficial"],
  prefer_official: true,
  prefer_local: true,
  prefer_entitled: true,
  provider_priority: [] as string[],
};

const ROW = {
  audio_languages: ["JA", "EN"],
  subtitle_languages: ["EN", "JA"],
  candidate_countries: [] as string[],
  current_country: "",
  language_rule: {},
  vpn_enabled: false,
  ranking_preferences: DEFAULT_RANKING,
  title_mode: "english",
  title_locale: "en-US",
};

/**
 * What `PUT /api/preferences/` answers: every serializer field, with the
 * written ones applied. `overrides` stands for server-side normalization.
 */
export function preferenceResponse(written: unknown = {}, overrides: unknown = {}) {
  const row = { ...ROW, ...(written as object), ...(overrides as object) };
  const ranking = row.ranking_preferences as object;
  return "reset" in ranking ? { ...row, ranking_preferences: DEFAULT_RANKING } : row;
}
