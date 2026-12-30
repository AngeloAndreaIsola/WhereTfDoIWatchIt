"use client";

import { useRef, useState } from "react";
import { HttpWriteError, setPersonalRating, type UserMovieData } from "@/lib/api";
import { invalidateCatalogCache, invalidateWatchlistCache } from "@/lib/navigationCache";

const SCORES = [1, 2, 3, 4, 5, 6, 7, 8, 9, 10];

/**
 * The viewer's data to show for a title: what the page loaded, or the last
 * rating answer when that is newer. A detail request started before a save can
 * land after it, and must not bring the old rating back.
 */
export function useRatedUserData(tmdbId: number, loaded: UserMovieData | null | undefined) {
  const [saved, setSaved] = useState<Record<number, UserMovieData>>({});
  const answer = saved[tmdbId];
  const loadedIsNewer =
    !!loaded && !!answer &&
    Date.parse(loaded.updated_at ?? "") > Date.parse(answer.updated_at ?? "");
  const userData = answer && !loadedIsNewer ? answer : loaded;

  // Keyed by the title that was rated, which may no longer be the one on screen.
  const recordRating = (ratedTmdbId: number, result: UserMovieData | null) =>
    setSaved((prev) => ({
      ...prev,
      [ratedTmdbId]: result ?? { is_watched: false, rating: null, updated_at: userData?.updated_at },
    }));

  return { userData, recordRating };
}

function errorMessage(error: unknown): string {
  if (error instanceof HttpWriteError && error.status === 404) {
    return "This title is not in your local library yet, so it cannot be rated.";
  }
  if (error instanceof HttpWriteError && error.status === 409) {
    return "This title's identity could not be verified, so it cannot be rated.";
  }
  return "Could not save your rating. Try again.";
}

interface RatingEditorProps {
  tmdbId: number;
  contentType: "movie" | "series";
  rating: number | null | undefined;
  onSaved: (tmdbId: number, userData: UserMovieData | null) => void;
}

/** Sets or clears the viewer's own rating. Render with a `key` per title. */
export default function RatingEditor({ tmdbId, contentType, rating, onSaved }: RatingEditorProps) {
  const [saving, setSaving] = useState(false);
  const [status, setStatus] = useState("");
  const [error, setError] = useState<string | null>(null);
  // Blocks a second submit before the pending state has rendered.
  const savingRef = useRef(false);

  const save = async (next: number | null) => {
    if (savingRef.current || next === (rating ?? null)) return;
    savingRef.current = true;
    setSaving(true);
    setError(null);
    setStatus("Saving your rating…");
    try {
      const { user_data } = await setPersonalRating(tmdbId, next, contentType);
      onSaved(tmdbId, user_data);
      invalidateCatalogCache();
      invalidateWatchlistCache();
      setStatus(user_data?.rating != null ? "Your rating was saved." : "Your rating was cleared.");
    } catch (err) {
      setStatus("");
      setError(errorMessage(err));
    } finally {
      savingRef.current = false;
      setSaving(false);
    }
  };

  // aria-disabled instead of disabled: the pressed button keeps keyboard focus.
  const buttonClass =
    "h-8 min-w-8 rounded-lg border px-2 text-sm transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500 aria-disabled:cursor-not-allowed aria-disabled:opacity-60";
  const idleClass =
    "border-gray-300 text-gray-700 hover:bg-gray-50 dark:border-gray-600 dark:text-gray-300 dark:hover:bg-gray-700";

  return (
    <div role="group" aria-label="Your personal rating, out of 10" aria-busy={saving} className="mt-3">
      <p className="text-sm font-semibold text-gray-900 dark:text-gray-100">
        {rating != null ? `Your rating: ${rating} / 10` : "Your rating: not rated (out of 10)"}
      </p>
      <div className="mt-1.5 flex flex-wrap gap-1.5">
        {SCORES.map((score) => (
          <button
            key={score}
            type="button"
            onClick={() => save(score)}
            aria-label={`Rate ${score} out of 10`}
            aria-pressed={rating === score}
            aria-disabled={saving}
            className={`${buttonClass} ${
              rating === score
                ? "border-amber-600 bg-amber-100 font-bold text-amber-900 underline dark:border-amber-400 dark:bg-amber-900/40 dark:text-amber-200"
                : idleClass
            }`}
          >
            {score}
          </button>
        ))}
        <button
          type="button"
          onClick={() => save(null)}
          aria-label="Clear your rating"
          aria-disabled={saving || rating == null}
          className={`${buttonClass} ${idleClass}`}
        >
          Clear
        </button>
      </div>
      <p role="status" className="mt-1 text-xs text-gray-500 dark:text-gray-400">{status}</p>
      {error && (
        <p role="alert" className="mt-1 text-sm text-red-700 dark:text-red-300">{error}</p>
      )}
    </div>
  );
}
