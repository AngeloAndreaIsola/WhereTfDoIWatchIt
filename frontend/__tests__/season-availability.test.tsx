import React from "react";
import { afterEach, expect, it, vi } from "vitest";
import { render, screen, within } from "@testing-library/react";
import SeriesDetailPage from "@/app/tv/[tmdb_id]/page";

const nav = vi.hoisted(() => ({ season: null as string | null }));
vi.mock("next/navigation", () => ({
  useRouter: () => ({ back: vi.fn() }),
  useSearchParams: () => ({ get: () => nav.season }),
}));
afterEach(() => { vi.unstubAllGlobals(); });

const offer = {
  service: "Stream", country: "US", offer_type: "subscription", quality: "hd",
  audio_languages: [], subtitle_languages: [], availability_evidence: "verified",
  url: "https://example.test/series", season_number: 1,
};

async function show(payload: object, season: number | null = null) {
  nav.season = season?.toString() ?? null;
  const fetchMock = vi.fn();
  for (const body of [{ audio_languages: [], subtitle_languages: [] }, {
    series: { tmdb_id: 550, title: "Series", content_type: "series", cast: [], genres: [] },
    seasons: [1, 2].map((n) => ({ season: n, name: `Season ${n}` })),
    selected_season: season, offers: [], watch_events: [], ...payload,
  }, { offers: [] }]) fetchMock.mockResolvedValueOnce({ ok: true, json: async () => body });
  vi.stubGlobal("fetch", fetchMock);
  render(<SeriesDetailPage params={{ tmdb_id: "550" }} />);
  await screen.findByRole("combobox", { name: "Season" });
}

it("keeps each link with its season when both seasons have offers", async () => {
  await show({ offers: [offer, { ...offer, season_number: 2, url: "https://example.test/2" }] });
  for (const n of [1, 2]) {
    const row = screen.getByRole("group", { name: `Season ${n}` });
    expect(within(row).getByRole("link")).toHaveAttribute("href", n === 1 ? offer.url : "https://example.test/2");
  }
});

it("labels a single season purchase on the series overview", async () => {
  await show({ purchase_offers: [{ ...offer, offer_type: "buy" }] });
  expect(screen.getByRole("group", { name: "Season 1" })).toHaveTextContent("Season 1");
});

it("identifies a single episode even in the main offers list", async () => {
  await show({ offers: [{ ...offer, episode_number: 3 }] }, 1);
  expect(screen.getByText("Season 1, Episode 3")).toBeVisible();
});

it("marks a show link with unknown season coverage", async () => {
  await show({ offers: [{ ...offer, season_number: null }] });
  expect(screen.getByText("Seasons unknown")).toBeVisible();
});

it("shows the country of a foreign season offer", async () => {
  await show({ offers: [{ ...offer, country: "NL" }] }, 1);
  expect(screen.getByText("NL")).toBeVisible();
});

it("does not fall back to a film link with the same number", async () => {
  await show({ offers: [{ ...offer, url: "" }] }, 1);
  expect(document.querySelector('a[href="/watch/550"]')).toBeNull();
});

it("keeps an empty season unknown after title rights end", async () => {
  await show({ availability: { state: "unavailable", reason: "resolved" },
    watchability: { status_label: "Unavailable" } }, 2);
  expect(screen.getByTestId("availability-state")).toHaveAttribute("data-state", "unknown");
  expect(screen.queryByText("Unavailable")).toBeNull();
});
