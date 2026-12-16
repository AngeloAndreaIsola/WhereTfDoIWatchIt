"use client";

import { useContext, useEffect, useMemo, useState, useSyncExternalStore } from "react";
import Image from "next/image";
import { PosterInventoryContext } from "./PosterInventory";
import type { TypedScraperCard } from "@/lib/api";
import {
  displayedPoster, POSTER_IMAGE_BASE, posterImageUrl, posterRequest, scraperPosterRequest,
  reportPosterFailure, schedulePoster, subscribeToPosters,
} from "@/lib/posterHydration";

interface Props {
  tmdbId?: number | null;
  contentType?: string;
  posterPath?: string | null;
  title: string;
  optimized?: boolean;
  scraperCard?: Pick<TypedScraperCard, "source" | "title" | "year" | "content_type">;
}

export default function TitlePoster({ tmdbId, contentType, posterPath, title, optimized, scraperCard }: Props) {
  const path = posterPath ?? "";
  const inventory = useContext(PosterInventoryContext);
  const request = useMemo(() => posterRequest(tmdbId, contentType, path)
    ?? (scraperCard ? scraperPosterRequest({
      source: scraperCard.source, title: scraperCard.title, year: scraperCard.year,
      contentType: scraperCard.content_type,
    }, path) : null),
  [tmdbId, contentType, path, scraperCard]);
  const original = posterImageUrl(path);
  const [failedUntypedUrl, setFailedUntypedUrl] = useState<string>();
  const url = useSyncExternalStore(
    subscribeToPosters,
    () => request ? displayedPoster(request, original) : original === failedUntypedUrl ? null : original,
    () => original,
  );
  const needsLookup = original ? url !== original : inventory === "standalone";
  useEffect(() => {
    if (request && needsLookup && inventory !== "inactive") return schedulePoster(request);
  }, [request, needsLookup, inventory]);

  if (!url && optimized) {
    return (
      <div className="flex h-full w-full flex-col items-center justify-center p-2 text-center text-xs text-gray-400 dark:text-gray-500">
        <span className="mb-1 text-2xl">🎬</span>
        <span>No Image</span>
      </div>
    );
  }
  if (!url) {
    return (
      <div className="w-full h-full flex items-center justify-center text-gray-400 text-xs">
        No Poster
      </div>
    );
  }

  function handleError() {
    if (!url) return;
    if (request) reportPosterFailure(request, url, url !== original);
    else setFailedUntypedUrl(url);
  }

  if (optimized && url.startsWith(POSTER_IMAGE_BASE + "/")) {
    return (
      <Image
        key={url}
        src={url}
        alt={title}
        fill
        sizes="(max-width: 640px) 50vw, (max-width: 768px) 33vw, (max-width: 1024px) 25vw, 20vw"
        className="object-cover transition-transform duration-300 group-hover:scale-105"
        onError={handleError}
      />
    );
  }

  // eslint-disable-next-line @next/next/no-img-element
  return <img key={url} src={url} alt={title} className="w-full h-full object-cover" onError={handleError} />;
}
