"use client";

import { useState, useEffect, useMemo } from "react";
import Link from "next/link";

import { useCurrentLocation } from "@/components/CurrentLocationProvider";
import MovieCard from "@/components/MovieCard";
import { PosterInventory } from "@/components/PosterInventory";
import SearchBar from "@/components/SearchBar";
import type { WatchableHomepage } from "@/lib/api";
import { fetchWatchableHomepage } from "@/lib/api";
import { useCommittedPreferences } from "@/lib/preferenceEvents";

type LaneState =
  | { status: "loading" }
  | { status: "error"; message: string }
  | { status: "ready"; data: WatchableHomepage };

function useWatchableLane(
  contentType: "movie" | "series",
  country: string,
  pageSize: 24 | 48,
  revision: number,
): LaneState {
  const [result, setResult] = useState<{ key: string; state: LaneState } | null>(null);
  const key = `${country}|${contentType}|${pageSize}|${revision}`;

  useEffect(() => {
    if (!country) return;
    const controller = new AbortController();
    setResult(null);

    fetchWatchableHomepage(contentType, country, pageSize, controller.signal)
      .then((data) => {
        if (!controller.signal.aborted) {
          setResult({ key, state: { status: "ready", data } });
        }
      })
      .catch((err: unknown) => {
        if (!controller.signal.aborted) {
          const message = err instanceof Error ? err.message : "Failed to load watchable titles";
          setResult({ key, state: { status: "error", message } });
        }
      });

    return () => controller.abort();
  }, [contentType, country, pageSize, key]);

  // A result for another country or preference revision is never shown,
  // even for the render before the effect runs.
  return result && result.key === key ? result.state : { status: "loading" };
}

const GRID = "grid grid-cols-2 gap-4 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-5";

function Lane({ heading, noun, note, country, state }: {
  heading: string;
  noun: string;
  note?: string;
  country: string;
  state: LaneState;
}) {
  return (
    <section aria-label={heading} className="space-y-4">
      <div>
        <h2 className="text-xl font-bold text-gray-900 dark:text-gray-100">{heading}</h2>
        {note && <p className="text-xs text-gray-500 dark:text-gray-400">{note}</p>}
      </div>

      {state.status === "loading" && (
        <div role="status" aria-label={`Loading ${noun}`} className={GRID}>
          {Array.from({ length: 10 }).map((_, i) => (
            <div key={i} className="aspect-[2/3] animate-pulse rounded-lg bg-gray-200 dark:bg-gray-700" />
          ))}
        </div>
      )}

      {state.status === "error" && (
        <div role="alert" className="rounded-lg border border-red-300 bg-red-50 px-4 py-3 text-sm text-red-700 dark:border-red-700 dark:bg-red-900/30 dark:text-red-400">
          {state.message}
        </div>
      )}

      {state.status === "ready" && (state.data.results.length > 0 ? (
        <>
          {state.data.count > state.data.results.length && (
            <p className="text-xs text-gray-500 dark:text-gray-400">
              Showing {state.data.results.length} of {state.data.count}
            </p>
          )}
          <div className={GRID}>
            {state.data.results.map((title) => (
              <div key={`${title.content_type}-${title.tmdb_id}`} className="flex flex-col gap-1">
                <MovieCard
                  movie={{
                    tmdb_id: title.tmdb_id,
                    content_type: title.content_type,
                    title: title.title,
                    year: title.year,
                    poster_path: title.poster_path,
                  }}
                />
                <p className="text-xs font-medium text-gray-600 dark:text-gray-300">
                  {title.watchability.status === "watchable_here"
                    ? `Watchable in ${country}`
                    : "Watchable with VPN"}
                </p>
              </div>
            ))}
          </div>
        </>
      ) : (
        <p className="py-4 text-sm text-gray-500 dark:text-gray-400">
          No watchable {noun} found for {country}.
        </p>
      ))}
    </section>
  );
}

export default function HomePage() {
  const { currentCountry, loading: locationLoading, error: locationError } = useCurrentLocation();
  const country = locationLoading ? "" : currentCountry;

  const preferences = useCommittedPreferences();
  const movies = useWatchableLane("movie", country, 24, preferences.revision);
  const series = useWatchableLane("series", country, 48, preferences.revision);

  const movieData = movies.status === "ready" ? movies.data : null;
  const seriesData = series.status === "ready" ? series.data : null;
  const posterTitles = useMemo(
    () => [...(movieData?.results ?? []), ...(seriesData?.results ?? [])],
    [movieData, seriesData],
  );

  return (
    <main className="mx-auto max-w-6xl px-4 py-8 sm:px-6 space-y-10">
      {/* Header */}
      <div className="text-center">
        <h1 className="text-3xl font-bold tracking-tight text-gray-900 dark:text-gray-100">
          Where TF Do I Watch It
        </h1>

        <p className="mt-1 text-sm text-gray-500 dark:text-gray-400">
          Browse movies and TV series you can watch, here or with a VPN.
        </p>
      </div>

      {/* Preferences */}
      <div className="-mt-4 flex justify-center">
        <Link
          href="/preferences"
          className="text-sm text-gray-500 opacity-50 hover:opacity-75 dark:text-gray-400"
          title="Preferences management"
        >
          Preferences
        </Link>
      </div>

      {/* SearchBar component */}
      <div>
        <SearchBar />
      </div>

      {(preferences.pending || preferences.failed) && (
        <p role="status" className="text-sm text-amber-700 dark:text-amber-400">
          {preferences.pending
            ? "Saving preferences… results will update once the change is saved."
            : "A preference change could not be confirmed as saved. Results may not include it."}
        </p>
      )}

      {locationLoading ? (
        <p role="status" className="text-sm text-gray-500 dark:text-gray-400">
          Loading your location…
        </p>
      ) : !country ? (
        <p role={locationError ? "alert" : undefined} className="text-sm text-gray-500 dark:text-gray-400">
          {locationError ? `${locationError}. ` : ""}
          Set your current location to see what you can watch.
        </p>
      ) : (
        <PosterInventory titles={posterTitles}>
          <Lane
            heading="Watchable Movies"
            noun="movies"
            country={country}
            state={movies}
          />
          <div className="pt-4 border-t border-gray-200 dark:border-gray-800">
            <Lane
              heading="Watchable Series"
              noun="series"
              note="Availability is per title; not every season or episode may be included."
              country={country}
              state={series}
            />
          </div>
        </PosterInventory>
      )}
    </main>
  );
}
