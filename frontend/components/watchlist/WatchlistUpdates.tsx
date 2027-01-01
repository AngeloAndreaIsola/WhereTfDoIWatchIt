"use client";

import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { posterImageUrl } from "@/lib/posterHydration";

type Entry = {
  id: number;
  content_type: "movie" | "series";
  tmdb_id: number;
  title: string;
  poster_path: string;
  provider_name: string;
  country: string;
  needs_vpn: boolean;
  found_at: string;
  is_read: boolean;
  watchable_now: boolean;
};

const url = "/api/watchlist/updates/";
const date = new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "short", timeZone: "UTC" });
const action = "rounded-md border border-gray-400 px-3 py-2 text-sm hover:bg-gray-100 dark:hover:bg-gray-700";

// Reuse an already loaded watchlist image without requesting a poster or metadata.
function Poster({ path }: { path: string }) {
  const canvas = useRef<HTMLCanvasElement>(null);
  useEffect(() => {
    const src = posterImageUrl(path);
    const image = Array.from(document.images).find(img => img.src === src);
    if (!image) return;
    const draw = () => {
      if (image.naturalWidth) canvas.current?.getContext("2d")?.drawImage(image, 0, 0, 96, 144);
    };
    if (image.complete) draw();
    else image.addEventListener("load", draw);
    return () => image.removeEventListener("load", draw);
  }, [path]);
  return (
    <div aria-hidden className="relative grid w-12 h-[72px] shrink-0 place-items-center rounded bg-gray-200 dark:bg-gray-700">
      🎬
      <canvas ref={canvas} width={96} height={144} className="absolute inset-0 w-full rounded" />
    </div>
  );
}

export default function WatchlistUpdates() {
  const toggle = useRef<HTMLButtonElement>(null);
  const heading = useRef<HTMLHeadingElement>(null);
  const [open, setOpen] = useState(false);
  const [entries, setEntries] = useState<Entry[]>([]);
  const [unread, setUnread] = useState(0);
  const [more, setMore] = useState(false);
  const [busy, setBusy] = useState(true);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  async function load(page: number, signal?: AbortSignal) {
    setBusy(true);
    setError("");
    try {
      const response = await fetch(`${url}?page=${page}`, { signal, cache: "no-store" });
      if (!response.ok) throw Error();
      const data = await response.json();
      if (signal?.aborted) return;
      if (!Array.isArray(data.results)) throw Error();
      setEntries(previous => {
        const merged = new Map<number, Entry>();
        for (const row of previous.concat(data.results)) merged.set(row.id, row);
        return Array.from(merged.values());
      });
      setUnread(data.unread_count);
      setMore(data.has_next);
      setNotice("Updates loaded.");
    } catch {
      if (!signal?.aborted) setError("Could not load updates.");
    } finally {
      if (!signal?.aborted) setBusy(false);
    }
  }

  useEffect(() => {
    const controller = new AbortController();
    void load(1, controller.signal);
    return () => controller.abort();
  }, []);

  useEffect(() => {
    if (open) heading.current?.focus();
  }, [open]);

  function close() {
    setOpen(false);
    toggle.current?.focus();
  }

  async function change(row?: Entry, dismiss = false) {
    if (busy) return;
    setBusy(true);
    setError("");
    try {
      const response = await fetch(url + (row ? `${row.id}/` : "read-all/"), {
        method: row ? "PATCH" : "POST",
        headers: { "Content-Type": "application/json" },
        body: row && JSON.stringify(dismiss ? { dismissed: true } : { read: !row.is_read }),
      });
      if (!response.ok) throw Error();
      const data = await response.json();
      setUnread(data.unread_count);
      if (!row) {
        setEntries(entries.map(entry => ({ ...entry, is_read: true })));
        setNotice("All marked read.");
      } else if (dismiss) {
        setEntries(entries.filter(entry => entry.id !== row.id));
        setNotice(`${row.title} dismissed.`);
        heading.current?.focus();
      } else {
        setEntries(entries.map(entry => entry.id === row.id ? data.entry : entry));
        setNotice(`${row.title} marked ${data.entry.is_read ? "read" : "unread"}.`);
      }
    } catch {
      setError("Could not save your change. Please try again.");
    } finally {
      setBusy(false);
    }
  }

  const groups = new Map<string, Entry[]>();
  for (const row of entries) {
    const day = row.found_at.slice(0, 10);
    if (!groups.has(day)) groups.set(day, []);
    groups.get(day)!.push(row);
  }

  return (
    <>
      <button ref={toggle} className={action} aria-expanded={open} aria-controls="watchlist-updates"
        onClick={() => open ? close() : setOpen(true)}>
        Updates{unread > 0 && ` (${unread})`}
      </button>
      <span className="sr-only" role="status">{notice} {unread} unread.</span>
      <section id="watchlist-updates" hidden={!open} aria-labelledby="updates-title"
        className="w-full rounded-xl border border-gray-300 p-3 dark:border-gray-600"
        onKeyDown={event => { if (event.key === "Escape") close(); }}>
        {open && <>
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 id="updates-title" tabIndex={-1} ref={heading} className="text-lg font-semibold">Updates</h2>
            <button className={action} aria-disabled={busy || !unread}
              onClick={() => { if (unread) void change(); }}>Mark all read</button>
          </div>
          {error && <p role="alert" className="mt-2 text-red-700 dark:text-red-300">{error}</p>}
          {!entries.length && !busy && !error && !more && (
            <p className="mt-2">Updates appear when we first confirm a watchlist title is watchable after its quiet period.</p>
          )}
          {Array.from(groups, ([day, rows]) => {
            const label = date.format(new Date(day));
            return (
              <div key={day}>
                {rows.length > 1 && <h3 className="mt-4 font-semibold">{rows.length} titles first seen on {label}</h3>}
                <ul className="divide-y divide-gray-300 dark:divide-gray-600">
                  {rows.map(row => (
                    <li key={row.id} className="flex gap-3 py-3 text-sm">
                      <Poster path={row.poster_path} />
                      <div className="min-w-0 space-y-1 break-words">
                        <Link prefetch={false} href={`/${row.content_type === "series" ? "tv" : "movie"}/${row.tmdb_id}`}
                          className="font-semibold underline">{row.title}</Link>
                        {!row.is_read && <span className="ml-2 text-blue-700 dark:text-blue-300">Unread</span>}
                        <p>First seen on {row.provider_name} on {label}</p>
                        <p>{row.country}{row.needs_vpn && " · VPN needed"}</p>
                        <p>{row.watchable_now ? "Watchable now" : "Not confirmed now"}</p>
                        <div className="flex flex-wrap gap-2 pt-1">
                          <button aria-disabled={busy} className={action} onClick={() => change(row)}>
                            {row.is_read ? "Mark unread" : "Mark read"}
                          </button>
                          <button aria-disabled={busy} className={action} onClick={() => change(row, true)}>Dismiss</button>
                        </div>
                      </div>
                    </li>
                  ))}
                </ul>
              </div>
            );
          })}
          {busy && <p role="status">Loading…</p>}
          {(more || (!entries.length && error)) && (
            <button className={action} disabled={busy} onClick={() => load(Math.floor(entries.length / 20) + 1)}>
              {error ? "Retry" : "Load more"}
            </button>
          )}
        </>}
      </section>
    </>
  );
}
