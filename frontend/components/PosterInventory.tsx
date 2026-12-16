"use client";

import { createContext, useEffect, type ReactNode } from "react";
import { posterImageUrl, posterRequest, schedulePoster } from "@/lib/posterHydration";

interface Title {
  tmdb_id?: number | null;
  content_type?: string;
  poster_path?: string | null;
}

export const PosterInventoryContext = createContext<"standalone" | "active" | "inactive">("standalone");

export function PosterInventory({ titles, active = true, children }: {
  titles: readonly (Title | undefined)[];
  active?: boolean;
  children: ReactNode;
}) {
  useEffect(() => {
    if (!active) return;
    const unsubscribe = titles.map((title) => {
      const path = title?.poster_path ?? "";
      if (posterImageUrl(path)) return;
      const request = posterRequest(title?.tmdb_id, title?.content_type, path);
      if (request) return schedulePoster(request);
    });
    return () => unsubscribe.forEach((remove) => remove?.());
  }, [titles, active]);

  return (
    <PosterInventoryContext.Provider value={active ? "active" : "inactive"}>
      {children}
    </PosterInventoryContext.Provider>
  );
}
