import Link from "next/link";
import React from "react";
import { AppNav } from "./AppNav";

/** Credits that the sources ask for wherever their data is shown. */
const SOURCES = [
  ["Streaming Availability API by Movie of the Night", "https://www.movieofthenight.com/about/api"],
  ["Watchmode", "https://www.watchmode.com/"],
  ["JustWatch", "https://www.justwatch.com/"],
] as const;

interface AppShellProps {
  children: React.ReactNode;
}

export function AppShell({ children }: AppShellProps) {
  return (
    <div className="min-h-screen bg-white text-gray-900 dark:bg-gray-950 dark:text-gray-100">
      <header className="border-b border-gray-200 dark:border-gray-800">
        <div className="mx-auto flex max-w-4xl items-center justify-between px-4 py-4 sm:px-6">
          <Link
            href="/"
            className="text-lg font-bold tracking-tight text-gray-900 hover:opacity-90 dark:text-gray-100"
          >
            Where TF Do I Watch It
          </Link>
          <AppNav />
        </div>
      </header>
      <div>{children}</div>
      <footer className="mx-auto max-w-4xl px-4 py-6 text-xs text-gray-600 dark:text-gray-400 sm:px-6">
        Availability data from{" "}
        {SOURCES.map(([name, url], index) => (
          <React.Fragment key={name}>
            {index > 0 && (index === SOURCES.length - 1 ? " and " : ", ")}
            <a href={url} target="_blank" rel="noreferrer" className="underline hover:no-underline">{name}</a>
          </React.Fragment>
        ))}{" "}
        and the services themselves. Film and series data from{" "}
        <a href="https://www.themoviedb.org/" target="_blank" rel="noreferrer" className="underline hover:no-underline">TMDB</a>.
        This product uses the TMDB API but is not endorsed or certified by TMDB.
      </footer>
    </div>
  );
}
