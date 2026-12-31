"use client";

import { useEffect, useState } from "react";
import { fetchCatalogCoverage, type CatalogCoverageResponse } from "@/lib/api";

const TITLE_GROUPS = [
  ["confirmed_included_or_free", "Confirmed, included or free"],
  ["confirmed_extra_payment", "Confirmed, extra payment only"],
  ["source_reported", "Reported by a source"],
  ["last_seen_earlier", "Last seen earlier"],
  ["uncertain", "Uncertain"],
  ["not_available_now", "Not available now"],
] as const;

const SERVICE_COUNTS = [
  ["catalogue_entries", "Stored entries"],
  ["unmatched_entries", "Entries not matched to a title yet"],
  ["entries_not_listed", "Stored entries that this page cannot show yet."],
] as const;

function readSentence(reads: CatalogCoverageResponse["reads"]): string {
  if (reads.state === "catalogue_read" && reads.last_catalogue_read_at) {
    const date = new Date(reads.last_catalogue_read_at).toLocaleDateString(undefined, {
      year: "numeric",
      month: "short",
      day: "numeric",
    });
    return `Catalogue last read on ${date}. Some titles may still be missing.`;
  }
  if (reads.state === "title_checks_only") {
    return "Only individual titles were checked. This is not the service's full catalogue.";
  }
  return "No recorded catalogue read for this country. Titles may be missing.";
}

export function CatalogCoverage({ providers, country }: { providers: string[]; country: string }) {
  const provider = providers.length === 1 ? providers[0] : "";
  const selectedCountry = /^[a-z]{2}$/i.test(country.trim()) ? country.trim().toUpperCase() : "";
  const key = provider && selectedCountry ? `${provider}|${selectedCountry}` : "";
  const [answer, setAnswer] = useState<{ key: string; data: CatalogCoverageResponse | null } | null>(null);

  useEffect(() => {
    if (!provider || !selectedCountry) return;
    const controller = new AbortController();
    const settle = (data: CatalogCoverageResponse | null) => {
      if (!controller.signal.aborted) setAnswer({ key, data });
    };
    fetchCatalogCoverage(provider, selectedCountry, controller.signal).then(settle, () => settle(null));
    return () => controller.abort();
  }, [provider, selectedCountry, key]);

  const current = answer?.key === key ? answer : null;
  return (
    <section
      aria-label="Catalogue coverage"
      className="rounded-xl border border-gray-200 dark:border-gray-800 bg-white dark:bg-gray-900 p-4 text-sm text-gray-600 dark:text-gray-400"
    >
      {!key ? (
        <p>Choose one service and one country to see how much we know about it.</p>
      ) : !current ? (
        <p role="status">Loading coverage…</p>
      ) : !current.data ? (
        <p role="alert">Coverage could not be loaded.</p>
      ) : (
        <CoverageDetails data={current.data} />
      )}
    </section>
  );
}

function CoverageDetails({ data }: { data: CatalogCoverageResponse }) {
  return (
    <div className="space-y-3">
      <h2 className="font-semibold text-gray-900 dark:text-gray-100">
        What we know about {data.provider.name} ({data.country})
      </h2>
      <p>
        {readSentence(data.reads)}
        {data.reads.latest_incomplete && " The latest read did not finish properly."}
      </p>
      {data.titles.known === 0 ? (
        <p>No titles known yet</p>
      ) : (
        <dl className="grid grid-cols-1 sm:grid-cols-2 gap-x-6 gap-y-1">
          <Count label="Titles known" value={data.titles.known} />
          {TITLE_GROUPS.map(([field, label]) => (
            <Count key={field} label={label} value={data.titles[field]} />
          ))}
        </dl>
      )}
      <h3 className="font-semibold text-gray-900 dark:text-gray-100">For this service in all countries</h3>
      <dl className="grid grid-cols-1 sm:grid-cols-2 gap-x-6 gap-y-1">
        {SERVICE_COUNTS.map(([field, label]) => (
          <Count key={field} label={label} value={data.service_wide[field]} />
        ))}
      </dl>
    </div>
  );
}

function Count({ label, value }: { label: string; value: number }) {
  return (
    <div className="flex justify-between gap-3">
      <dt className="text-gray-600 dark:text-gray-400">{label}</dt>
      <dd className="font-semibold text-gray-900 dark:text-gray-100">{value}</dd>
    </div>
  );
}
