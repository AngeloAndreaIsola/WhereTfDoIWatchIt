"use client";

import { useRef, useState } from "react";

import { invalidateCatalogCache, invalidateWatchlistCache } from "@/lib/navigationCache";
import { enqueuePreferenceRowSave, latestPreferenceSave, usePreferenceDraftOwner } from "@/lib/preferenceEvents";

export interface TitleChoice {
  title_mode: string;
  title_locale: string;
}

export const DEFAULT_TITLE_CHOICE: TitleChoice = { title_mode: "english", title_locale: "en-US" };

const MODES = [
  { value: "english", label: "English titles", desc: "The English title of every film and series" },
  { value: "original", label: "Original titles", desc: "The title in the language it was made in" },
  { value: "local", label: "Local titles", desc: "The title in a language you choose, when there is one" },
];

const LANGUAGES = [
  { value: "en-US", label: "English" },
  { value: "nl-NL", label: "Dutch" },
  { value: "it-IT", label: "Italian" },
  { value: "fr-FR", label: "French" },
  { value: "de-DE", label: "German" },
  { value: "es-ES", label: "Spanish" },
  { value: "pt-PT", label: "Portuguese" },
  { value: "ja-JP", label: "Japanese" },
];

/** `saved` is null until the current choice has been read. */
export default function TitlePreferences({ saved }: { saved: TitleChoice | null }) {
  usePreferenceDraftOwner("titles");
  const [edits, setEdits] = useState<Partial<TitleChoice>>({});
  const editCount = useRef(0);
  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const choice = { ...(saved ?? DEFAULT_TITLE_CHOICE), ...edits };

  const edit = (patch: Partial<TitleChoice>) => {
    editCount.current += 1;
    setMessage("");
    setEdits((current) => ({ ...current, ...patch }));
  };

  const handleSave = async () => {
    const editsAtSubmit = editCount.current;
    setSaving(true);
    setError("");
    setMessage("");
    const queued = enqueuePreferenceRowSave(
      "titles",
      { title_mode: choice.title_mode, title_locale: choice.title_locale },
      "Failed to save title preferences",
      choice,
      () => {
        // Cached pages still hold titles in the previous language.
        invalidateCatalogCache();
        invalidateWatchlistCache();
      },
    );
    const id = latestPreferenceSave("titles");
    const result = await queued;
    if (latestPreferenceSave("titles") !== id) return;
    setSaving(false);
    if (result.status === "failed") setError(result.error);
    else if (editCount.current === editsAtSubmit) setMessage("Title preferences saved.");
  };

  return (
    <section className="mt-8 rounded-xl border border-gray-200 bg-white p-6 dark:border-gray-700 dark:bg-gray-800/60 shadow-xs">
      <h2 id="titles-heading" className="text-lg font-semibold text-gray-900 dark:text-gray-100">Titles</h2>
      <p id="titles-help" className="mt-1 text-xs text-gray-500 dark:text-gray-400">
        Choose how titles are shown. A title you edited yourself always stays as you wrote it.
      </p>

      <fieldset
        aria-labelledby="titles-heading"
        aria-describedby="titles-help"
        disabled={!saved}
        className="mt-4 space-y-3 disabled:opacity-50"
      >
        {MODES.map((mode) => (
          <label key={mode.value} className="flex items-center gap-3 text-sm text-gray-700 dark:text-gray-300 cursor-pointer">
            <input
              type="radio"
              name="title-mode"
              value={mode.value}
              checked={choice.title_mode === mode.value}
              onChange={() => edit({ title_mode: mode.value })}
              className="h-4 w-4 border-gray-300 text-blue-600 focus:ring-blue-500 dark:border-gray-600 dark:bg-gray-700"
            />
            <span>
              <strong>{mode.label}</strong> – {mode.desc}
            </span>
          </label>
        ))}

        {choice.title_mode === "local" && (
          <div>
            <label htmlFor="title-locale" className="block text-sm font-semibold text-gray-900 dark:text-gray-100">
              Local language
            </label>
            <select
              id="title-locale"
              value={choice.title_locale}
              onChange={(e) => edit({ title_locale: e.target.value })}
              className="mt-1 w-full rounded-lg border border-gray-300 bg-gray-50 px-3 py-2 text-sm text-gray-900 dark:border-gray-600 dark:bg-gray-800 dark:text-gray-100"
            >
              {!LANGUAGES.some((language) => language.value === choice.title_locale) && (
                <option value={choice.title_locale}>{choice.title_locale}</option>
              )}
              {LANGUAGES.map((language) => (
                <option key={language.value} value={language.value}>{language.label}</option>
              ))}
            </select>
          </div>
        )}
      </fieldset>

      <div className="mt-6 flex flex-wrap items-center justify-end gap-3 border-t border-gray-100 pt-4 dark:border-gray-700">
        {error && <p role="alert" className="text-sm text-red-700 dark:text-red-400">{error}</p>}
        <p role="status" className="text-sm text-emerald-700 dark:text-emerald-300">{message}</p>
        <button
          type="button"
          onClick={handleSave}
          disabled={!saved}
          className="rounded-lg bg-blue-600 px-4 py-2 text-xs font-semibold text-white shadow-xs hover:bg-blue-700 disabled:opacity-50 dark:bg-blue-500 dark:hover:bg-blue-600 transition-all"
        >
          {saving ? "Saving…" : "Save Title Preferences"}
        </button>
      </div>
    </section>
  );
}
