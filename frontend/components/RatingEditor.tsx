"use client";

import { useCallback, useLayoutEffect, useRef, useState } from "react";
import { HttpWriteError, setPersonalRating, type UserMovieData } from "@/lib/api";
import { invalidateCatalogCache, invalidateWatchlistCache } from "@/lib/navigationCache";

const SCORES = [1, 2, 3, 4, 5, 6, 7, 8, 9, 10];

export function useMountedRef() {
  const mounted = useRef(false);
  useLayoutEffect(() => {
    mounted.current = true;
    return () => { mounted.current = false; };
  }, []);
  return mounted;
}

// Keep the server's fractional seconds (Date.parse truncates to milliseconds).
function version(date = "") {
  const micros = date.match(/\.(\d+)/)?.[1].padEnd(6, "0").slice(3, 6) ?? "0";
  return (Date.parse(date) || 0) * 1000 + Number(micros);
}

// Lives above the keyed detail view so an A → B → A visit shares A's save sequence.
export function useRatedUserData(tmdbId: number, kind: "movie" | "series") {
  const mounted = useMountedRef();
  const sequence = useRef<Record<number, number>>({});
  const [saved, setSaved] = useState<Record<number, UserMovieData>>({});
  const record = useCallback((result: UserMovieData | null | undefined, write = false) => {
    if (!mounted.current || (!write && !result)) return;
    setSaved((prev) => {
      const current = prev[tmdbId];
      const next = result ?? { is_watched: false, rating: null, updated_at: current?.updated_at };
      const diff = version(next.updated_at) - version(current?.updated_at);
      if (current && (diff < 0 || (!write && diff === 0))) return prev;
      return { ...prev, [tmdbId]: next };
    });
  }, [mounted, tmdbId]);

  const saveRating = async (rating: number | null) => {
    const request = (sequence.current[tmdbId] ?? 0) + 1;
    sequence.current[tmdbId] = request;
    const { user_data } = await setPersonalRating(tmdbId, rating, kind);
    invalidateCatalogCache();
    invalidateWatchlistCache();
    if (sequence.current[tmdbId] === request) record(user_data, true);
    return user_data;
  };
  return { userData: saved[tmdbId], record, saveRating };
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
  rating: number | null | undefined;
  saveRating: (rating: number | null) => Promise<UserMovieData | null>;
}

/** Sets or clears the viewer's own rating. Render with a `key` per title. */
export default function RatingEditor({ rating, saveRating }: RatingEditorProps) {
  const mounted = useMountedRef();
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
      const user_data = await saveRating(next);
      if (!mounted.current) return;
      setStatus(user_data?.rating != null ? "Your rating was saved." : "Your rating was cleared.");
    } catch (err) {
      if (!mounted.current) return;
      setStatus("");
      setError(errorMessage(err));
    } finally {
      savingRef.current = false;
      if (mounted.current) setSaving(false);
    }
  };

  // aria-disabled instead of disabled: the pressed button keeps keyboard focus.
  const buttonClass =
    "h-8 min-w-8 rounded-lg border px-2 text-sm transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500 aria-disabled:cursor-not-allowed aria-disabled:opacity-60";
  const idleClass =
    "border-gray-300 text-gray-700 hover:bg-gray-50 dark:border-gray-600 dark:text-gray-300 dark:hover:bg-gray-700";

  return (
    <div role="group" aria-label="Your personal rating, out of 10" className="mt-3">
      <p className="text-sm font-semibold text-gray-900 dark:text-gray-100">
        {rating != null ? `Your rating: ${rating} / 10` : "Your rating: not rated (out of 10)"}
      </p>
      <div aria-busy={saving} className="mt-1.5 flex flex-wrap gap-1.5">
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
