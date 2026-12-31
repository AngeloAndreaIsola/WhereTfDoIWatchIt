import React from "react";
import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

vi.mock("next/link", () => ({
  default: ({
    href,
    children,
    ...props
  }: {
    href: string;
    children: React.ReactNode;
    [key: string]: unknown;
  }) => React.createElement("a", { href, ...props }, children),
}));

const routerPush = vi.fn();
const routerReplace = vi.fn();
vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: routerPush, replace: routerReplace }),
  usePathname: () => "/catalog",
  useSearchParams: () => new URLSearchParams(),
}));

describe("Unified catalog page", () => {
  const mockFetch = vi.fn();

  beforeEach(() => {
    routerPush.mockReset();
    mockFetch.mockClear();
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  function setupFetch(
    unifiedResponse: Record<string, unknown>,
    options?: { providers?: unknown[]; prefs?: unknown; posterPath?: string }
  ) {
    mockFetch.mockImplementation((url: string) => {
      const urlStr = url.toString();
      if (urlStr.includes("/api/preferences/")) {
        return Promise.resolve({
          ok: true,
          status: 200,
          json: async () => options?.prefs ?? { audio_languages: [], subtitle_languages: [] },
        });
      }
      if (urlStr.includes("/api/v2/unofficial/providers/")) {
        return Promise.resolve({
          ok: true,
          status: 200,
          json: async () => ({
            count: (options?.providers ?? []).length,
            results: options?.providers ?? [],
          }),
        });
      }
      if (urlStr.includes("/api/providers/")) {
        return Promise.resolve({
          ok: true,
          status: 200,
          json: async () => options?.providers ?? [],
        });
      }
      if (urlStr.includes("/api/catalog/unified/")) {
        return Promise.resolve({
          ok: true,
          status: 200,
          json: async () => unifiedResponse,
        });
      }
      if (options?.posterPath && urlStr.endsWith("/poster/")) {
        return Promise.resolve(Response.json({ poster_path: options.posterPath }));
      }
      return Promise.resolve({
        ok: true,
        status: 200,
        json: async () => ({ results: [] }),
      });
    });
    vi.stubGlobal("fetch", mockFetch);
  }

  it("renders the unified catalog page title and provider filter without tabs", async () => {
    setupFetch({ count: 0, results: [], total_pages: 1 });

    const CatalogPage = (await import("@/app/catalog/page")).default;
    render(React.createElement(CatalogPage));

    expect(screen.getByText("Catalog")).toBeInTheDocument();
    expect(
      screen.getByText("Browse the titles we know about. This is not a complete list of what each service offers.")
    ).toBeInTheDocument();
    expect(screen.queryByText("Official Sources")).not.toBeInTheDocument();
    expect(screen.queryByText("Unofficial Sources")).not.toBeInTheDocument();

    await waitFor(() => {
      expect(
        screen.getByText(/No catalog titles found matching your search and filter criteria/)
      ).toBeInTheDocument();
    });
  });

  it("applies language and provider-category filters to the unified API and URL", async () => {
    setupFetch({ count: 0, results: [], total_pages: 1 });

    const CatalogPage = (await import("@/app/catalog/page")).default;
    const user = userEvent.setup();
    render(React.createElement(CatalogPage));

    await screen.findByText(/No catalog titles found matching your search and filter criteria/);
    await user.selectOptions(screen.getByLabelText("Audio language"), "EN");
    await user.selectOptions(screen.getByLabelText("Subtitle language"), "FR");
    await user.click(screen.getByLabelText("Unofficial sources"));
    await user.click(screen.getByRole("button", { name: "Apply filters" }));

    await waitFor(() => {
      expect(
        mockFetch.mock.calls.some(([url]) =>
          String(url).includes("audio_languages=EN") &&
          String(url).includes("subtitle_languages=FR") &&
          String(url).includes("provider_categories=scraper")
        )
      ).toBe(true);
    });
    expect(routerReplace).toHaveBeenCalledWith(
      expect.stringContaining("audio_languages=EN"),
      { scroll: false }
    );
    expect(routerReplace.mock.calls.at(-1)?.[0]).toContain("provider_categories=scraper");
  });

  it("displays official and scraper catalog items in unified grid", async () => {
    setupFetch({
      count: 2,
      page: 1,
      total_pages: 1,
      results: [
        {
          id: "official_1",
          tmdb_id: 101,
          source: "official",
          source_indicator: "Official",
          title: "Official Movie",
          year: 2021,
          poster_path: "/poster1.jpg",
          content_type: "movie",
          provider: { slug: "netflix", name: "Netflix", category: "official" },
          watchability: {
            status: "watchable_here",
            status_symbol: "🟢",
            status_label: "Watchable here",
            best_offer: {
              country: "US",
              service: "netflix",
              service_display: "Netflix",
              url: "https://netflix.com",
              is_current_country: true,
            },
          },
          watch_url: "https://netflix.com",
        },
        {
          id: "unofficial_2",
          tmdb_id: null,
          source: "scraper",
          source_indicator: "Scraper",
          title: "Test Anime",
          year: 2023,
          poster_path: "/poster2.jpg",
          content_type: "series",
          provider: { slug: "kisskh", name: "KissKH", category: "scraper" },
          unofficial_details: {
            scraped_url: "https://example.com/anime",
            confidence_score: 0.95,
            is_confirmed: true,
            audio_languages: ["JA"],
            subtitle_languages: ["EN"],
          },
          watch_url: "https://example.com/anime",
        },
      ],
    });

    const CatalogPage = (await import("@/app/catalog/page")).default;
    render(React.createElement(CatalogPage));

    await waitFor(() => {
      expect(screen.getByText("Official Movie")).toBeInTheDocument();
      expect(screen.getByText("Test Anime")).toBeInTheDocument();
    });

    expect(screen.getByText("Official")).toBeInTheDocument();
    expect(screen.getByText("Scraper")).toBeInTheDocument();
    expect(screen.getByText("Watch on KissKH")).toBeInTheDocument();
  });

  it("hydrates a mapped scraper card through the typed poster endpoint", async () => {
    setupFetch({
      count: 1,
      page: 1,
      total_pages: 1,
      results: [{
        id: "scraper_1",
        tmdb_id: 8123,
        source: "scraper",
        source_indicator: "Scraper",
        title: "Mapped Series",
        year: null,
        poster_path: "",
        content_type: "series",
        provider: { slug: "hydra", name: "Hydra", category: "scraper" },
      }],
    }, { posterPath: "/series.jpg" });

    const CatalogPage = (await import("@/app/catalog/page")).default;
    render(React.createElement(CatalogPage));

    expect(await screen.findByAltText("Mapped Series")).toHaveAttribute("src", expect.stringContaining("/series.jpg"));
    const requests = mockFetch.mock.calls.filter(([url]) => String(url).endsWith("/poster/"));
    expect(requests).toHaveLength(1);
    expect(requests[0][0]).toBe("/api/movie/8123/poster/");
    expect(JSON.parse(requests[0][1].body)).toEqual({ content_type: "series", poster_path: "" });
  });

  it.each([
    ["movie", "", "/movie/8123", 8, ", may no longer be available"],
    ["series", "/stored.jpg", "/tv/8123", 1, ""],
  ])("shows a matched %s with its last-seen date and no poster lookup", async (contentType, poster, href, days, warning) => {
    const seen = new Date(Date.now() - days * 86_400_000).toISOString();
    setupFetch({
      count: 1,
      page: 1,
      total_pages: 1,
      results: [{
        id: `matched_${contentType}_8123`,
        tmdb_id: 8123,
        source: "matched",
        source_indicator: "SVOD",
        title: "Stored Title",
        year: null,
        poster_path: poster,
        content_type: contentType,
        provider: { slug: "netflix", name: "Netflix", category: "official" },
        watchability: null,
        unofficial_details: null,
        watch_url: null,
        last_seen: seen,
      }],
    }, { posterPath: "/looked-up.jpg" });

    const CatalogPage = (await import("@/app/catalog/page")).default;
    render(React.createElement(CatalogPage));

    const heading = await screen.findByRole("heading", { name: "Stored Title" });
    const card = within(heading.closest("div.rounded-xl") as HTMLElement);
    const date = new Date(seen).toLocaleDateString(undefined, {
      year: "numeric", month: "short", day: "numeric",
    });
    expect(card.getByText(`Last seen on ${date}${warning}`)).toBeInTheDocument();
    expect(card.getByText(/Netflix/)).toBeInTheDocument();
    expect(card.getByText("SVOD")).toBeInTheDocument();
    expect(card.getAllByRole("link").map((link) => link.getAttribute("href"))).toEqual([href]);
    expect(card.queryByRole("button")).not.toBeInTheDocument();
    if (poster) fireEvent.error(card.getByAltText("Stored Title"));
    expect(await card.findByText("No Poster")).toBeInTheDocument();
    await new Promise((resolve) => setTimeout(resolve, 50));
    expect(mockFetch.mock.calls.filter(([url]) => String(url).endsWith("/poster/"))).toEqual([]);
  });

  it("shows scrape panel when clicking Scrape Unofficial Sources", async () => {
    setupFetch({ count: 0, results: [] });

    const CatalogPage = (await import("@/app/catalog/page")).default;
    render(React.createElement(CatalogPage));

    await waitFor(() => {
      expect(
        screen.getByText(/No catalog titles found matching your search and filter criteria/)
      ).toBeInTheDocument();
    });

    const scrapeLink = screen.getByText("Scrape Sources");
    await userEvent.click(scrapeLink);

    expect(screen.getByText(/Search Query \(optional\)/)).toBeInTheDocument();
    expect(screen.getByText("Run Scrape")).toBeInTheDocument();

    const runButton = screen.getByRole("button", { name: /Run Scrape/i });
    expect(runButton).toBeDisabled();
  });

  it("handles API error when loading catalog", async () => {
    mockFetch.mockImplementation((url: string) => {
      const urlStr = url.toString();
      if (urlStr.includes("/api/catalog/unified/")) {
        return Promise.resolve({
          ok: false,
          status: 500,
          json: async () => ({ error: "Server error" }),
        });
      }
      return Promise.resolve({
        ok: true,
        status: 200,
        json: async () => ({ results: [] }),
      });
    });
    vi.stubGlobal("fetch", mockFetch);

    const CatalogPage = (await import("@/app/catalog/page")).default;
    render(React.createElement(CatalogPage));

    await waitFor(() => {
      expect(
        screen.getByText(/No catalog titles found matching your search and filter criteria/)
      ).toBeInTheDocument();
    });
  });
});
