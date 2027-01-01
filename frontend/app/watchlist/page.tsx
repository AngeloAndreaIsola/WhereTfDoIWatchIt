"use client";

import { useEffect, useLayoutEffect, useCallback, useMemo, useRef, useState } from "react";
import Link from "next/link";
import TitlePoster from "@/components/TitlePoster";
import { PosterInventory } from "@/components/PosterInventory";
import { useSearchParams, useRouter } from "next/navigation";
import { FilterBar, FilterState } from "@/components/FilterBar";
import { useCurrentLocation } from "@/components/CurrentLocationProvider";
import { watchlistPageCache, invalidateWatchlistCache, invalidateCatalogCache, getWatchlistCacheEpoch } from "@/lib/navigationCache";
import { VpnWatchModal } from "@/components/VpnWatchModal";
import { WhyCantIWatchModal, ExcludedOffer } from "@/components/WhyCantIWatchModal";
import { Pagination } from "@/components/Pagination";
import { formatLastSeen } from "@/lib/time";
import WatchlistRefreshButton from "@/components/WatchlistRefreshButton";
import WatchlistUpdates from "@/components/watchlist/WatchlistUpdates";
import AvailabilityStatusPanel from "@/components/AvailabilityStatusPanel";
import LeavingSoonSection from "@/components/LeavingSoonSection";
import {
  addToWatchlist,
  markMovieWatched,
  unmarkMovieWatched,
  removeWatchlistItem,
} from "@/lib/api";

interface WatchlistItemRow {
  movie?: {
    id?: number;
    tmdb_id?: number;
    title?: string;
    content_type?: string;
    year?: number;
    poster_path?: string;
    user_data?: {
      is_watched?: boolean;
    };
  };
  user_data?: {
    is_watched?: boolean;
    rating?: number | null;
    review?: string;
    updated_at?: string;
  } | null;
  is_watched?: boolean;
  watchability?: {
    status?: string;
    status_symbol?: string;
    status_label?: string;
    /** Queue-side state: pending | checked | failed | never_checked. */
    refresh_state?: string;
    best_offer?: {
      country: string;
      service: string;
      service_display?: string;
      url: string;
      is_current_country: boolean;
    };
    explanation?: string[];
    excluded_offers?: ExcludedOffer[];
    last_seen_at?: string | null;
  };
}

const buildWatchlistQuery = (filters: FilterState, page: number): string => {
  const params = new URLSearchParams();
  if (filters.q) params.set("q", filters.q);
  if (filters.content_type !== "all") params.set("type", filters.content_type);
  if (filters.genre) params.set("genre", filters.genre);
  if (filters.year_min) params.set("year_min", filters.year_min);
  if (filters.year_max) params.set("year_max", filters.year_max);
  if (filters.providers.length > 0) params.set("providers", filters.providers.join(","));
  if (filters.country) params.set("country", filters.country);
  if (filters.status) params.set("status", filters.status);
  if (filters.quality) params.set("quality", filters.quality);
  if (filters.score_min) params.set("score_min", filters.score_min);
  if (filters.sort_by) params.set("sort_by", filters.sort_by);
  if (filters.watched && filters.watched !== "all")
    params.set("watched", filters.watched);
  if (filters.access) params.set("access", filters.access);
  if (filters.duration_min) params.set("duration_min", filters.duration_min);
  if (filters.duration_max) params.set("duration_max", filters.duration_max);
  filters.actors.forEach((a) => params.append("actor_id", `${a.id}:${a.name}`));
  if (page > 1) params.set("page", page.toString());
  return params.toString();
};

const WATCHLIST_OWNED_KEYS = ["q", "type", "genre", "year_min", "year_max", "providers", "country", "status", "quality", "score_min", "sort_by", "watched", "access", "duration_min", "duration_max", "actor_id", "page"];
const parseFiltersFromURL = (sp: URLSearchParams): FilterState => {
    const providers = sp.get("providers");
    const actors = sp.getAll("actor_id");
    return {
      q: sp.get("q") || "",
      content_type: sp.get("type") || "all",
      genre: sp.get("genre") || "",
      year_min: sp.get("year_min") || "",
      year_max: sp.get("year_max") || "",
      actors: actors.map((a) => {
        const [id, name] = a.split(":");
        return { id: Number(id), name: name || "" };
      }).filter((a) => a.id),
      providers: providers ? providers.split(",") : [],
      country: sp.get("country") || "",
      status: sp.get("status") || "",
      quality: sp.get("quality") || "",
      score_min: sp.get("score_min") || "",
      sort_by: sp.get("sort_by") || "",
      watched: sp.get("watched") || "all",
      access: sp.get("access") || "",
      duration_min: sp.get("duration_min") || "",
      duration_max: sp.get("duration_max") || "",
      audio_languages: "",
      subtitle_languages: "",
      provider_categories: [],
    };
  };

function parseWatchlistURL(raw: string) {
  const params = new URLSearchParams(raw);
  return { filters: parseFiltersFromURL(params), page: Number(params.get("page") || "1") || 1 };
}
function watchlistReportParams(filters: FilterState, page: number, currentCountry: string) {
    const params = new URLSearchParams();
    params.set("page", page.toString());
    params.set("page_size", "24");
    if (filters.q) params.set("q", filters.q);
    if (filters.content_type !== "all") params.set("type", filters.content_type);
    if (filters.genre) params.set("genre", filters.genre);
    if (filters.year_min) params.set("year_min", filters.year_min);
    if (filters.year_max) params.set("year_max", filters.year_max);
    if (filters.providers && filters.providers.length > 0) {
      params.set("provider", filters.providers.join(","));
    }
    if (filters.status) params.set("status", filters.status);
    if (filters.score_min) params.set("score_min", filters.score_min);
    if (filters.sort_by) params.set("sort_by", filters.sort_by);
    if (filters.watched && filters.watched !== "all")
      params.set("watched", filters.watched);
    if (filters.access) params.set("access", filters.access);
    if (filters.duration_min) params.set("duration_min", filters.duration_min);
    if (filters.duration_max) params.set("duration_max", filters.duration_max);
    filters.actors.forEach((a) => params.append("actor_id", a.id.toString()));
    if (currentCountry) params.set("current_country", currentCountry);

    return params;
}
const watchlistSignature = (filters: FilterState, page: number, country: string) => watchlistReportParams(filters, page, country).toString();

export default function WatchlistPage() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const { currentCountry } = useCurrentLocation();

  const rawQuery = searchParams?.toString() || "";
  const initial = parseWatchlistURL(rawQuery);
  const initialWatchlistFilters = initial.filters;
  const initialWatchlistPage = initial.page;

  const watchlistCacheKey = JSON.stringify({
    filters: initialWatchlistFilters,
    page: initialWatchlistPage,
    country: currentCountry,
  });

  const cachedWatchlist = watchlistPageCache.get(watchlistCacheKey) as
    | {
        items: WatchlistItemRow[];
        page: number;
        paginationInfo: { totalPages: number; hasNext: boolean; hasPrevious: boolean };
        filters: FilterState;
        scrollY: number;
      }
    | undefined;

  const [filters, setFilters] = useState<FilterState>(
    (cachedWatchlist?.filters as FilterState) ?? initialWatchlistFilters
  );
  const [items, setItems] = useState<WatchlistItemRow[]>(cachedWatchlist?.items ?? []);
  const [page, setPage] = useState<number>(cachedWatchlist?.page ?? initialWatchlistPage);
  const [paginationInfo, setPaginationInfo] = useState({
    totalPages: cachedWatchlist?.paginationInfo?.totalPages ?? 1,
    hasNext: cachedWatchlist?.paginationInfo?.hasNext ?? false,
    hasPrevious: cachedWatchlist?.paginationInfo?.hasPrevious ?? false,
  });
  const [loading, setLoading] = useState(!cachedWatchlist);
  const [loadedPosterPage, setLoadedPosterPage] = useState(cachedWatchlist ? watchlistSignature(cachedWatchlist.filters, cachedWatchlist.page, currentCountry) : null);
  const [loadedCacheKey, setLoadedCacheKey] = useState(cachedWatchlist ? watchlistCacheKey : null);
  const posterTitles = useMemo(() => items.map((row) => row.movie), [items]);
  const reportSignature = watchlistSignature(filters, page, currentCountry);
  const [error, setError] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [pendingWatched, setPendingWatched] = useState<string | null>(null);
  const [refreshKey, setRefreshKey] = useState(0);
  const [leavingSoonRefreshKey, setLeavingSoonRefreshKey] = useState(0);
  const abortRef = useRef<AbortController | null>(null);
  const fetchGenerationRef = useRef(0);
  const activeRef = useRef({ filters, page, country: currentCountry });
  const observedRef = useRef({ raw: rawQuery, router });
  const mountedRef = useRef(false);
  const refreshRevisionRef = useRef(0);
  const renderedCacheKeyRef = useRef<string | null>(cachedWatchlist ? watchlistCacheKey : null);
  const restoredScrollRef = useRef(false);
  const skipInitialWatchlistFetchRef = useRef(!!cachedWatchlist);

  const invalidateRequest = useCallback(() => {
    fetchGenerationRef.current += 1;
    abortRef.current?.abort();
  }, []);
  useLayoutEffect(() => {
    mountedRef.current = true;
    return () => { mountedRef.current = false; invalidateRequest(); };
  }, [invalidateRequest]);

  const transition = useCallback((nextFilters: FilterState, nextPage: number, local: boolean) => {
    if (!mountedRef.current) return;
    const prior = activeRef.current;
    const target = buildWatchlistQuery(nextFilters, nextPage);
    if (nextPage === prior.page && target === buildWatchlistQuery(prior.filters, prior.page)) return;
    if (watchlistSignature(nextFilters, nextPage, prior.country) !== watchlistSignature(prior.filters, prior.page, prior.country)) invalidateRequest();
    activeRef.current = { ...prior, filters: nextFilters, page: nextPage };
    setFilters(nextFilters);
    setPage(nextPage);
    if (local) {
      const observed = observedRef.current;
      const state = parseWatchlistURL(observed.raw);
      if (nextPage === state.page && target === buildWatchlistQuery(state.filters, state.page)) return;
      const merged = new URLSearchParams(observed.raw);
      WATCHLIST_OWNED_KEYS.forEach(key => merged.delete(key));
      new URLSearchParams(target).forEach((value, key) => merged.append(key, value));
      const query = merged.toString();
      observed.router.replace(query ? `/watchlist/?${query}` : "/watchlist/", { scroll: false });
    }
  }, [invalidateRequest]);

  // An actual committed snapshot, not inferred router provenance, owns the
  // route. Compare with active intent; equivalent reports stay in flight.
  useLayoutEffect(() => {
    const distinct = rawQuery !== observedRef.current.raw;
    observedRef.current = { raw: rawQuery, router };
    if (activeRef.current.country !== currentCountry) {
      invalidateRequest();
      activeRef.current = { ...activeRef.current, country: currentCountry };
    }
    if (distinct) {
      const next = parseWatchlistURL(rawQuery);
      transition(next.filters, next.page, false);
    }
  }, [rawQuery, router, currentCountry, transition, invalidateRequest]);

  useLayoutEffect(() => {
    if (!loading && loadedCacheKey) renderedCacheKeyRef.current = loadedCacheKey;
  }, [loading, loadedCacheKey]);

  const [vpnModalState, setVpnModalState] = useState<{
    isOpen: boolean;
    requiredCountry: string;
    serviceName: string;
    watchUrl: string;
  }>({
    isOpen: false,
    requiredCountry: "US",
    serviceName: "",
    watchUrl: "",
  });

  const [whyModalState, setWhyModalState] = useState<{
    isOpen: boolean;
    title: string;
    explanations: string[];
    excludedOffers: ExcludedOffer[];
  }>({
    isOpen: false,
    title: "",
    explanations: [],
    excludedOffers: [],
  });

  const refreshWatchlistData = () => {
    invalidateWatchlistCache();
    invalidateCatalogCache();
    if (!mountedRef.current) return;
    // Reset-class completion follows the latest active query, not the
    // initiating render. Revalidation also occurs when page 1 is unchanged.
    invalidateRequest();
    refreshRevisionRef.current += 1;
    transition(activeRef.current.filters, 1, true);
    setRefreshKey(refreshRevisionRef.current);
    setLeavingSoonRefreshKey((key) => key + 1);
  };

  const handleSetFilters = (next: FilterState) => {
    const names = new Map(activeRef.current.filters.actors.map(actor => [actor.id, actor.name]));
    const reconciled = { ...next, actors: next.actors.map(actor => ({ ...actor, name: names.get(actor.id) ?? actor.name })) };
    // An explicit consumer callback with unchanged applied state still supports
    // the existing refresh/error contract; it never retries a URL replace.
    // Real FilterBar suppresses no-op Apply/Reset callbacks itself.
    if (activeRef.current.page === 1 && buildWatchlistQuery(reconciled, 1) === buildWatchlistQuery(activeRef.current.filters, activeRef.current.page)) {
      invalidateRequest();
      refreshRevisionRef.current += 1;
      setRefreshKey(refreshRevisionRef.current);
      return;
    }
    transition(reconciled, 1, true);
  };
  const handlePageChange = (nextPage: number) => transition(activeRef.current.filters, nextPage, true);

  // Re-reads the currently filtered query. Every request has an
  // AbortController and a generation number: a response arriving after a
  // newer request (or after a mutation) is discarded instead of overwriting
  // fresher rows.
  useEffect(() => {
    if (reportSignature !== watchlistSignature(activeRef.current.filters, activeRef.current.page, activeRef.current.country) || refreshKey !== refreshRevisionRef.current) return;
    if (skipInitialWatchlistFetchRef.current) {
      skipInitialWatchlistFetchRef.current = false;
      return;
    }
    const { filters, page, country: currentCountry } = activeRef.current;
    const key = JSON.stringify({ filters, page, country: currentCountry });
    const requestEpoch = getWatchlistCacheEpoch();
    const signature = watchlistSignature(filters, page, currentCountry);
    const revision = refreshRevisionRef.current;
    abortRef.current?.abort();
    const controller = new AbortController();
    abortRef.current = controller;
    const generation = ++fetchGenerationRef.current;
    const valid = () => mountedRef.current && !controller.signal.aborted && generation === fetchGenerationRef.current && requestEpoch === getWatchlistCacheEpoch() && revision === refreshRevisionRef.current && signature === watchlistSignature(activeRef.current.filters, activeRef.current.page, activeRef.current.country);
    setLoading(true);
    const params = watchlistReportParams(filters, page, currentCountry);

    setError(null);
    const resPromise = fetch(`/api/watchlist/report/?${params.toString()}`, {
      signal: controller.signal,
    });
    if (!resPromise || typeof resPromise.then !== "function") {
      setLoading(false);
      return;
    }

    resPromise
      .then(async (res) => {
        if (!res || !res.ok) {
          const errData =
            res && typeof res.json === "function"
              ? await res.json().catch(() => ({}))
              : {};
          throw new Error(
            errData.error ||
              `Failed to load watchlist (${res ? res.status : 500})`
          );
        }
        return res.json();
      })
      .then((data) => {
        if (!valid()) {
          return;
        }
        // Handle array response for backwards compatibility or report wrapper
        const reportList = Array.isArray(data) ? data : data.report || [];
        const p = data.pagination || {};
        const totalPages = Math.max(1, p.total_pages || 1);
        // A mutation can remove the final row of a page. Move to the last
        // valid page instead of stranding the user on an empty one.
        if (page > totalPages) {
          transition(activeRef.current.filters, totalPages, true);
          return;
        }
        setItems(reportList);
        setLoadedPosterPage(signature);
        setLoadedCacheKey(key);
        setPaginationInfo({
          totalPages,
          hasNext: !!p.has_next,
          hasPrevious: !!p.has_previous,
        });
        watchlistPageCache.set({
          key,
          items: reportList,
          page,
          paginationInfo: {
            totalPages,
            hasNext: !!p.has_next,
            hasPrevious: !!p.has_previous,
          },
          filters,
          scrollY: typeof window !== "undefined" ? window.scrollY : 0,
          cachedAt: Date.now(),
          extra: { refreshKey },
        });
      })
      .catch((err: Error) => {
        if (!valid()) {
          return;
        }
        setError(err.message || "Failed to load watchlist");
        // Keep the previously rendered rows — a failed refresh must not
        // erase what the user was looking at.
      })
      .finally(() => {
        if (valid()) {
          setLoading(false);
        }
      });
    return () => controller.abort();
  }, [reportSignature, refreshKey, transition]);

  // Restore scroll position when a cached page is rendered immediately.
  useEffect(() => {
    if (restoredScrollRef.current) return;
    if (loading) return;
    const cached = (loadedCacheKey ? watchlistPageCache.get(loadedCacheKey) : undefined) as { scrollY: number } | undefined;
    if (cached) {
      window.scrollTo(0, cached.scrollY || 0);
      restoredScrollRef.current = true;
    }
  }, [loading, loadedCacheKey]);

  // Persist scroll position for the cached entry on unmount.
  useEffect(() => {
    return () => {
      if (renderedCacheKeyRef.current) watchlistPageCache.updateScroll(renderedCacheKeyRef.current, window.scrollY);
    };
  }, []);

  const handleWatchClick = (
    bestOffer: { country: string; service: string; url: string; is_current_country: boolean }
  ) => {
    if (!bestOffer) return;
    if (bestOffer.is_current_country) {
      window.open(bestOffer.url, "_blank", "noopener,noreferrer");
    } else {
      setVpnModalState({
        isOpen: true,
        requiredCountry: bestOffer.country,
        serviceName: bestOffer.service,
        watchUrl: bestOffer.url,
      });
    }
  };

  const openWhyModal = (item: WatchlistItemRow) => {
    const movie = item.movie || {};
    const watchRes = item.watchability || {};
    setWhyModalState({
      isOpen: true,
      title: movie.title || "Untitled",
      explanations: watchRes.explanation || [
        "No qualifying subscription/provider found.",
      ],
      excludedOffers: watchRes.excluded_offers || [],
    });
  };

  // Manual watchlist management functions
  const handleAddToWatchlist = async (tmdbId: number, contentType: "movie" | "series" = "movie") => {
    try {
      const result = await addToWatchlist(tmdbId, contentType);
      console.log("Added to watchlist:", result);
      invalidateWatchlistCache();
      invalidateCatalogCache();
      // Refresh watchlist data
      refreshWatchlistData();
    } catch (err) {
      console.error("Failed to add to watchlist:", err);
    }
  };

  // A watched mutation changes membership of the active watched filter, so
  // the only reliable source of truth afterwards is the same filtered query
  // the page renders. Re-running it also refreshes pagination counts, the
  // summary and the empty state. Local row edits are deliberately avoided:
  // they are how an unwatched row used to survive an Unwatched filter.
  const revalidateWatchedMutation = () => {
    invalidateWatchlistCache();
    invalidateCatalogCache();
    if (!mountedRef.current) return;
    invalidateRequest();
    refreshRevisionRef.current += 1;
    setRefreshKey(refreshRevisionRef.current);
  };

  const handleMarkWatched = async (tmdbId: number, contentType: "movie" | "series") => {
    setActionError(null);
    setPendingWatched(`${contentType}:${tmdbId}`);
    try {
      await markMovieWatched(tmdbId, {
        watched_date: new Date().toISOString().split("T")[0],
      }, contentType);
      revalidateWatchedMutation();
    } catch (err) {
      // Preserve the previous rows; only report the failure.
      if (mountedRef.current) setActionError(
        err instanceof Error ? err.message : "Failed to mark as watched"
      );
    } finally {
      if (mountedRef.current) setPendingWatched(null);
    }
  };

  const handleUnmarkWatched = async (tmdbId: number, contentType: "movie" | "series") => {
    setActionError(null);
    setPendingWatched(`${contentType}:${tmdbId}`);
    try {
      await unmarkMovieWatched(tmdbId, contentType);
      revalidateWatchedMutation();
    } catch (err) {
      if (mountedRef.current) setActionError(
        err instanceof Error ? err.message : "Failed to unmark as watched"
      );
    } finally {
      if (mountedRef.current) setPendingWatched(null);
    }
  };

  // Current filters/page as a query string, carried to the import page so
  // coming back restores the same view.
  const watchlistQuery = buildWatchlistQuery(filters, page);
  const importHref = watchlistQuery
    ? `/watchlist/import/?${watchlistQuery}`
    : "/watchlist/import";

  return (
    <div className="max-w-4xl mx-auto px-4 py-8 space-y-6">
      <div>
        <div className="flex flex-wrap items-center justify-between gap-2 text-gray-900 dark:text-gray-100">
          <h1 className="text-2xl font-bold">Wishlist / Watchlist</h1>
          <WatchlistUpdates />
        </div>
        <p className="text-sm text-gray-500 dark:text-gray-400 mt-1">
          All titles you want to watch. Unavailable items are greyed out with
          explanations.
        </p>
      </div>

      {/* ─── Import / Export entry point ───────────────────────────────────── */}
      <section className="rounded-xl border border-gray-200 bg-white p-4 shadow-xs dark:border-gray-700 dark:bg-gray-800">
        <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <h2 className="text-sm font-semibold text-gray-900 dark:text-gray-100">
              Import / Export
            </h2>
            <p className="mt-0.5 text-xs text-gray-500 dark:text-gray-400">
              Import your watchlist from Letterboxd, Google, or CSV — or export
              a backup.
            </p>
          </div>
          <Link
            href={importHref}
            className="inline-flex shrink-0 items-center justify-center rounded-lg bg-blue-600 px-4 py-2 text-sm font-medium text-white shadow-xs hover:bg-blue-700 dark:bg-blue-500 dark:hover:bg-blue-600"
          >
            Import / Export
          </Link>
        </div>
      </section>

      {/* ─── Bulk availability refresh ─────────────────────────────────────── */}
      <section className="rounded-xl border border-gray-200 bg-white p-4 shadow-xs dark:border-gray-700 dark:bg-gray-800">
        <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <h2 className="text-sm font-semibold text-gray-900 dark:text-gray-100">
              Availability
            </h2>
            <p className="mt-0.5 text-xs text-gray-500 dark:text-gray-400">
              Re-check every watchlisted title against the streaming
              catalogues now — queued in the background, so rate limits may
              spread it over time.
            </p>
          </div>
          <WatchlistRefreshButton onRefreshed={refreshWatchlistData} />
        </div>
        {/* Source-first breakdown. This owns no state a reload could lose: it
            re-reads the persisted run state on mount, so a refresh survives a
            browser reload instead of vanishing with the component. */}
        <AvailabilityStatusPanel onCompleted={refreshWatchlistData} />
      </section>

      {/* ─── Leaving Soon departures ─────────────────────────────────────── */}
      <LeavingSoonSection
        country={currentCountry}
        refreshKey={leavingSoonRefreshKey}
      />

      <FilterBar
        filters={filters}
        onChange={handleSetFilters}
        showStatusFilter={true}
      />

      {actionError && (
        <div
          role="alert"
          className="p-4 bg-red-50 dark:bg-red-900/30 border border-red-200 dark:border-red-800 rounded-xl text-red-800 dark:text-red-200 text-sm font-medium"
        >
          {actionError}
        </div>
      )}

      {error && (
        <div
          role="alert"
          className="p-4 bg-red-50 dark:bg-red-900/30 border border-red-200 dark:border-red-800 rounded-xl text-red-800 dark:text-red-200 text-sm font-medium"
        >
          {error}
        </div>
      )}
      {loading ? (
        <div className="py-12 text-center text-gray-500 animate-pulse">
          Loading wishlist items...
        </div>
      ) : items.length === 0 ? (
        <div className="py-12 text-center border border-dashed border-gray-300 dark:border-gray-800 rounded-xl p-8">
          <p className="text-gray-600 dark:text-gray-400 font-medium">
            Your wishlist is empty.
          </p>
        </div>
      ) : (
        <PosterInventory titles={posterTitles} active={loadedPosterPage === reportSignature}>
          <div className="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-3 gap-4">
            {items.map((row, idx) => {
              const movie = row.movie || {};
              const contentType = movie.content_type === "series" ? "series" : "movie";
              const savingWatched = pendingWatched === `${contentType}:${movie.tmdb_id}`;
              const watchRes = row.watchability || {};
              const bestOffer = watchRes.best_offer;
              const status = watchRes.status || "unknown";
              const symbol = watchRes.status_symbol || "⚪";
              const label = watchRes.status_label || "Unknown";

              const isWatchable =
                status === "watchable_here" || status === "watchable_vpn";
              // 🔵 Checking… is transient queue state, not a verdict — the
              // card stays undimmed until the check lands (⚫ / 🟢 / …).
              // 🕓 Needs recheck is last-known evidence, not a negative.
              const isDimmed =
                !isWatchable && status !== "checking" && status !== "needs_recheck";
              const isWatched = !!(row.user_data?.is_watched ?? row.is_watched ?? movie.user_data?.is_watched);

              return (
                <div
                  key={movie.id || idx}
                  className={`bg-white dark:bg-gray-900 border rounded-xl overflow-hidden shadow-sm flex flex-col transition-all ${
                    isDimmed
                      ? "border-gray-200 dark:border-gray-800/60 opacity-60 grayscale hover:opacity-100 hover:grayscale-0"
                      : "border-gray-200 dark:border-gray-800 hover:shadow-md"
                  }`}
                >
                  <Link
                    href={
                      movie.content_type === "series"
                        ? `/tv/${movie.tmdb_id}`
                        : `/movie/${movie.tmdb_id}`
                    }
                  >
                    <div className="aspect-[2/3] bg-gray-100 dark:bg-gray-800 relative">
                      <TitlePoster
                        tmdbId={movie.tmdb_id}
                        contentType={movie.content_type}
                        posterPath={movie.poster_path}
                        title={movie.title || "Poster"}
                      />
                      <span className="absolute top-2 right-2 px-2 py-1 rounded-md text-xs font-bold bg-black/70 text-white backdrop-blur-sm">
                        {symbol} {label}
                      </span>
                      {status === "needs_recheck" && (
                        <span
                          data-testid="last-seen"
                          className="absolute top-9 right-2 px-2 py-0.5 rounded-md text-[10px] font-semibold bg-black/60 text-white"
                        >
                          {formatLastSeen(watchRes.last_seen_at)}
                        </span>
                      )}
                    </div>
                  </Link>

                  <div className="p-4 flex-1 flex flex-col justify-between space-y-3">
                    <div>
                      <h3 className="font-bold text-gray-900 dark:text-gray-100 line-clamp-1">
                        {movie.title}
                      </h3>
                      <p className="text-xs text-gray-500">
                        <span>
                          {movie.content_type === "series"
                            ? "TV Series"
                            : "Movie"}
                        </span>
                        {movie.year && <span> • {movie.year}</span>}
                        {movie.year && (
                          <span className="sr-only">{movie.year}</span>
                        )}
                      </p>
                    </div>

                    {isWatchable && bestOffer ? (
                      <div className="space-y-2">
                        <div className="bg-gray-50 dark:bg-gray-800/60 p-2.5 rounded-lg text-xs space-y-1">
                          <p className="font-bold text-gray-700 dark:text-gray-300">
                            Best way to watch:
                          </p>
                          <p className="text-indigo-600 dark:text-indigo-400 font-semibold">
                            {bestOffer.country
                              ? `${bestOffer.service_display || bestOffer.service} (${bestOffer.country})`
                              : bestOffer.service_display ||
                                bestOffer.service}
                          </p>
                        </div>
                        <button
                          onClick={() => handleWatchClick(bestOffer)}
                          className="w-full py-2 text-xs font-semibold rounded-lg bg-indigo-600 hover:bg-indigo-700 text-white transition-colors"
                        >
                          Watch Now
                        </button>
                      </div>
                    ) : (
                      <button
                        onClick={() => openWhyModal(row)}
                        className="w-full py-2 text-xs font-medium rounded-lg border border-gray-300 dark:border-gray-700 text-gray-700 dark:text-gray-300 hover:bg-gray-50 dark:hover:bg-gray-800 transition-colors"
                      >
                        Why can&apos;t I watch this?
                      </button>
                    )}

                    {/* Manual watchlist management buttons */}
                    <div className="space-y-2 mt-3">
                      {movie.tmdb_id ? (
                        <div className="space-y-2">
                          <div className="p-2 bg-green-50 dark:bg-green-900/30 rounded-lg text-xs text-green-700 dark:text-green-300">
                            ✓ In Watchlist
                          </div>
                          {isWatched ? (
                            <button
                              onClick={() => {
                                if (movie.tmdb_id) {
                                  handleUnmarkWatched(movie.tmdb_id, contentType);
                                }
                              }}
                              disabled={savingWatched}
                              className="w-full py-2 text-xs font-medium rounded-lg border border-emerald-300 dark:border-emerald-700 text-emerald-700 dark:text-emerald-300 hover:bg-emerald-50 dark:hover:bg-emerald-800/30 transition-colors disabled:opacity-50"
                            >
                              {savingWatched
                                ? "Saving…"
                                : "✓ Watched — Click to Unmark"}
                            </button>
                          ) : (
                            <button
                              onClick={() => {
                                if (movie.tmdb_id) {
                                  handleMarkWatched(movie.tmdb_id, contentType);
                                }
                              }}
                              disabled={savingWatched}
                              className="w-full py-2 text-xs font-medium rounded-lg border border-purple-300 dark:border-purple-700 text-purple-700 dark:text-purple-300 hover:bg-purple-50 dark:hover:bg-purple-800/30 transition-colors disabled:opacity-50"
                            >
                              {savingWatched
                                ? "Saving…"
                                : "✓ Mark as Watched"}
                            </button>
                          )}
                          <button
                            onClick={() => {
                              if (movie.tmdb_id) {
                                removeWatchlistItem(movie.tmdb_id, contentType)
                                  .then(() => {
                                    invalidateWatchlistCache();
                                    invalidateCatalogCache();
                                    refreshWatchlistData();
                                  })
                                  .catch(err => console.error('Failed to remove from watchlist:', err));
                              }
                            }}
                            className="w-full py-2 text-xs font-medium rounded-lg border border-red-300 dark:border-red-700 text-red-700 dark:text-red-300 hover:bg-red-50 dark:hover:bg-red-800/30 transition-colors"
                          >
                            ✕ Remove from Watchlist
                          </button>
                        </div>
                      ) : (
                        <button
                          onClick={() => {
                            if (movie?.tmdb_id) {
                              handleAddToWatchlist(
                                movie.tmdb_id,
                                movie.content_type === "series" ? "series" : "movie"
                              );
                            }
                          }}
                          className={`w-full py-2 text-xs font-medium rounded-lg border transition-colors ${
                            isWatchable
                              ? "border-green-300 dark:border-green-700 text-green-700 dark:text-green-300 bg-green-50 dark:bg-green-800/30 cursor-not-allowed"
                              : "border-green-300 dark:border-green-700 text-green-700 dark:text-green-300 hover:bg-green-50 dark:hover:bg-green-800/30"
                          }`}
                        >
                          + Add to Watchlist
                        </button>
                      )}
                    </div>
                  </div>
                </div>
              );
            })}
          </div>

          <Pagination
            page={page}
            totalPages={paginationInfo.totalPages}
            hasNext={paginationInfo.hasNext}
            hasPrevious={paginationInfo.hasPrevious}
            onPageChange={handlePageChange}
          />
        </PosterInventory>
      )}

      <VpnWatchModal
        isOpen={vpnModalState.isOpen}
        onClose={() =>
          setVpnModalState({ ...vpnModalState, isOpen: false })
        }
        requiredCountry={vpnModalState.requiredCountry}
        serviceName={vpnModalState.serviceName}
        watchUrl={vpnModalState.watchUrl}
      />

      <WhyCantIWatchModal
        isOpen={whyModalState.isOpen}
        onClose={() =>
          setWhyModalState({ ...whyModalState, isOpen: false })
        }
        title={whyModalState.title}
        explanations={whyModalState.explanations}
        excludedOffers={whyModalState.excludedOffers}
      />
    </div>
  );
}
