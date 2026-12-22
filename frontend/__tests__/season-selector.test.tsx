import React from "react";
import { describe, it, expect, vi, beforeEach } from "vitest";
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import SeriesDetailPage from "@/app/tv/[tmdb_id]/page";
import { fetchPrimeSeriesOffers } from "@/lib/api";

const nav = vi.hoisted(() => ({
  push: vi.fn(),
  replace: vi.fn(),
  season: null as string | null,
  country: undefined as string | undefined,
}));

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: nav.push, replace: nav.replace, back: vi.fn() }),
  useSearchParams: () => ({
    get: (key: string) => (key === "season" ? nav.season : null),
  }),
}));

vi.mock("next/link", () => ({
  default: ({ href, children, ...props }: { href: string; children: React.ReactNode; [key: string]: unknown }) =>
    React.createElement("a", { href, ...props }, children),
}));

vi.mock("next/image", () => ({
  default: (props: Record<string, unknown>) => {
    const { fill, sizes, priority, ...rest } = props;
    void fill; void sizes; void priority; // Next-only props intentionally omitted from the DOM stub.
    return React.createElement("img", rest);
  },
}));

vi.mock("@/components/CurrentLocationProvider", async () => {
  const actual = await vi.importActual<
    typeof import("@/components/CurrentLocationProvider")
  >("@/components/CurrentLocationProvider");
  return {
    ...actual,
    useCurrentLocation: () => {
      const location = actual.useCurrentLocation();
      return {
        ...location,
        currentCountry: nav.country ?? location.currentCountry,
      };
    },
  };
});

interface MockedResponse {
  ok?: boolean;
  status?: number;
  body: unknown;
}

function response({ ok = true, status = 200, body }: MockedResponse) {
  return { ok, status, json: async () => body };
}

function mockFetch(responses: MockedResponse[]) {
  const fetchMock = vi.fn();
  for (const item of responses) {
    fetchMock.mockResolvedValueOnce(response(item));
  }
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

function mockFetchRoutes(
  routes: Record<
    string,
    () => ReturnType<typeof response> | Promise<ReturnType<typeof response>>
  >
) {
  const fetchMock = vi.fn((input: RequestInfo | URL) => {
    const url =
      typeof input === "string"
        ? input
        : input instanceof URL
          ? input.toString()
          : input.url;
    const handler = routes[url];
    if (!handler) {
      return Promise.reject(new Error(`Unexpected fetch URL: ${url}`));
    }
    return Promise.resolve(handler());
  });
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

const seasons = [
  { season: 1, name: "Season 1", episode_count: 10, poster_path: "/s1.jpg" },
  { season: 2, name: "Season 2", episode_count: 8, poster_path: "/s2.jpg" },
  { season: 3, name: "Season 3", episode_count: 6, poster_path: "/s3.jpg" },
];

const offer = (service: string) => ({
  country: "US",
  service,
  offer_type: "subscription",
  quality: "hd",
  url: "https://example.com/watch",
  audio_languages: ["EN"],
  subtitle_languages: ["EN"],
  ranking: { audio_rank: 0, subtitle_rank: 0, quality_rank: 0, is_language_match: true },
});

const seriesBody = {
  series: {
    id: 7,
    tmdb_id: 1396,
    title: "Breaking Bad",
    year: 2008,
    poster_path: "/bb.jpg",
    tmdb_rating: 9.5,
    overview: "A chemistry teacher turns to crime.",
    genres: [],
    cast: [],
    director: [],
    content_type: "series",
  },
  user_data: null,
  is_in_watchlist: false,
  watch_events: [],
  offers: [offer("Prime Video")],
};

const seriesBodyWithSeasons = { ...seriesBody, seasons, selected_season: null };
const preferencesBody = { audio_languages: ["EN"], subtitle_languages: ["EN"] };
const unofficialBody = { offers: [] };

const verifiedEpisodeOffer = (
  seasonNumber: number,
  episodeNumber: number,
  episodeUrl: string,
  country = "US",
  service = "Netflix",
) => ({
  ...offer(service),
  country,
  url: episodeUrl,
  season_number: seasonNumber,
  episode_number: episodeNumber,
  availability_evidence: "verified" as const,
});

/** preferences → series offers → scraper offers (mount order). */
const baseResponses = [
  { body: preferencesBody },
  { body: seriesBodyWithSeasons },
  { body: unofficialBody },
];

describe("Series season selector", () => {
  beforeEach(() => {
    vi.unstubAllGlobals();
    nav.push.mockReset();
    nav.replace.mockReset();
    nav.season = null;
    nav.country = undefined;
  });

  it("defaults to all seasons and keeps the unfiltered request", async () => {
    const fetchMock = mockFetch(baseResponses);

    render(React.createElement(SeriesDetailPage, { params: { tmdb_id: "1396" } }));

    const select = (await screen.findByRole("combobox", { name: "Season" })) as HTMLSelectElement;
    expect(select).toHaveValue("");
    expect(screen.getByRole("option", { name: "All seasons" })).toBeInTheDocument();
    expect(screen.getAllByRole("option")).toHaveLength(4);
    expect(fetchMock).toHaveBeenCalledWith("/api/prime/series/1396/");
    expect(screen.getByText("Prime Video")).toBeInTheDocument();
  });

  it("fetches only the chosen season and updates the URL", async () => {
    const fetchMock = mockFetch([
      ...baseResponses,
      { body: { ...seriesBodyWithSeasons, offers: [offer("Netflix")], selected_season: 2 } },
    ]);
    const user = userEvent.setup();

    render(React.createElement(SeriesDetailPage, { params: { tmdb_id: "1396" } }));
    const select = (await screen.findByRole("combobox", { name: "Season" })) as HTMLSelectElement;

    await user.selectOptions(select, "2");

    expect(await screen.findByText("Netflix")).toBeInTheDocument();
    expect(select).toHaveValue("2");
    expect(fetchMock).toHaveBeenCalledWith("/api/prime/series/1396/?season=2");
    expect(nav.replace).toHaveBeenCalledWith("/tv/1396?season=2");
    // Preferences, initial offers and scraper offers still happened once each.
    expect(fetchMock).toHaveBeenCalledTimes(4);
  });

  it("shows an inline loading line while the season is fetched", async () => {
    const fetchMock = vi.fn();
    for (const item of baseResponses) {
      fetchMock.mockResolvedValueOnce(response(item));
    }
    let finishSeason!: (value: unknown) => void;
    fetchMock.mockReturnValueOnce(
      new Promise((resolve) => {
        finishSeason = resolve;
      })
    );
    vi.stubGlobal("fetch", fetchMock);
    const user = userEvent.setup();

    render(React.createElement(SeriesDetailPage, { params: { tmdb_id: "1396" } }));
    const select = (await screen.findByRole("combobox", { name: "Season" })) as HTMLSelectElement;

    await user.selectOptions(select, "3");

    expect(
      await screen.findByText("Updating season availability…")
    ).toBeInTheDocument();

    finishSeason(
      response({
        body: {
          ...seriesBodyWithSeasons,
          offers: [offer("Max")],
          selected_season: 3,
        },
      })
    );

    expect(await screen.findByText("Max")).toBeInTheDocument();
    await waitFor(() =>
      expect(screen.queryByText("Updating season availability…")).not.toBeInTheDocument()
    );
  });

  it("honours a season deep link on first load", async () => {
    nav.season = "2";
    const fetchMock = mockFetch([
      { body: preferencesBody },
      {
        body: {
          ...seriesBodyWithSeasons,
          offers: [offer("Netflix")],
          selected_season: 2,
        },
      },
      { body: unofficialBody },
    ]);

    render(React.createElement(SeriesDetailPage, { params: { tmdb_id: "1396" } }));

    const select = (await screen.findByRole("combobox", { name: "Season" })) as HTMLSelectElement;
    expect(select).toHaveValue("2");
    expect(fetchMock).toHaveBeenCalledWith("/api/prime/series/1396/?season=2");
    expect(fetchMock).not.toHaveBeenCalledWith("/api/prime/series/1396/");
    expect(await screen.findByText("Netflix")).toBeInTheDocument();
  });

  it("reuses the empty state when the chosen season has no offers", async () => {
    mockFetch([
      ...baseResponses,
      { body: { ...seriesBodyWithSeasons, offers: [], selected_season: 3 } },
    ]);
    const user = userEvent.setup();

    render(React.createElement(SeriesDetailPage, { params: { tmdb_id: "1396" } }));
    const select = (await screen.findByRole("combobox", { name: "Season" })) as HTMLSelectElement;
    expect(screen.getByText("Prime Video")).toBeInTheDocument();

    await user.selectOptions(select, "3");

    // The offer list is genuinely empty for this season. P9: with no verdict
    // the page must say the season's availability is unknown, not unavailable.
    await waitFor(() =>
      expect(screen.getByTestId("availability-state")).toHaveAttribute(
        "data-state",
        "unknown",
      ),
    );
    expect(screen.queryByText("Prime Video")).not.toBeInTheDocument();
  });

  it("shows episode-level offers separately for the selected season only", async () => {
    const episodeOffer = (
      seasonNumber: number,
      episodeNumber: number,
      episodeUrl: string,
      country: string,
    ) => ({
      ...offer("Netflix"),
      country,
      url: episodeUrl,
      season_number: seasonNumber,
      episode_number: episodeNumber,
      availability_evidence: "verified" as const,
    });

    mockFetch([
      ...baseResponses,
      {
        body: {
          ...seriesBodyWithSeasons,
          offers: [],
          selected_season: 2,
          episode_offers: [
            episodeOffer(2, 3, "https://example.com/s2e3", "GB"),
            episodeOffer(1, 9, "https://example.com/s1e9", "US"),
          ],
        },
      },
    ]);
    const user = userEvent.setup();

    render(React.createElement(SeriesDetailPage, { params: { tmdb_id: "1396" } }));
    const select = (await screen.findByRole("combobox", { name: "Season" })) as HTMLSelectElement;

    await user.selectOptions(select, "2");

    expect(
      await screen.findByRole("heading", { name: "Episode-level availability" })
    ).toBeInTheDocument();
    expect(screen.getByText(/Individual episodes only/)).toBeInTheDocument();
    expect(screen.getByText(/full season availability is not/i)).toBeInTheDocument();
    expect(screen.getByText("Episode 3")).toBeInTheDocument();

    const exactLink = screen
      .getAllByRole("link")
      .find((link) => link.getAttribute("href") === "https://example.com/s2e3");
    expect(exactLink).toBeTruthy();
    expect(screen.queryByText("GB")).toBeInTheDocument();
    expect(
      screen.getAllByRole("link").some((link) => link.getAttribute("href") === "https://example.com/s1e9")
    ).toBe(false);
    expect(screen.queryByText("Episode 9")).not.toBeInTheDocument();
    expect(screen.queryByText("Best Match")).not.toBeInTheDocument();
  });

  it("keeps only verified episode rows with URLs", async () => {
    nav.season = "2";
    const verifiedUrl = "https://example.com/s2e4-verified";
    const staleUrl = "https://example.com/s2e5-stale";
    const reportedUrl = "https://example.com/s2e6-source-reported";
    const missingUrl = "https://example.com/s2e7-missing";
    mockFetchRoutes({
      "/api/preferences/": () => response({ body: preferencesBody }),
      "/api/v2/unofficial/movie/1396/offers/?content_type=series": () =>
        response({ body: unofficialBody }),
      "/api/prime/series/1396/?season=2": () =>
        response({
          body: {
            ...seriesBodyWithSeasons,
            offers: [],
            selected_season: 2,
            episode_offers: [
              verifiedEpisodeOffer(2, 4, verifiedUrl, "US", "Netflix"),
              {
                ...verifiedEpisodeOffer(2, 5, staleUrl, "US", "Netflix"),
                availability_evidence: "stale" as const,
              },
              {
                ...verifiedEpisodeOffer(2, 6, reportedUrl, "US", "Netflix"),
                availability_evidence: "source_reported" as const,
              },
              {
                ...verifiedEpisodeOffer(2, 7, missingUrl, "US", "Netflix"),
                availability_evidence: undefined,
              },
            ],
          },
        }),
    });

    render(
      React.createElement(SeriesDetailPage, { params: { tmdb_id: "1396" } })
    );

    expect(await screen.findByText("Episode 4")).toBeInTheDocument();
    const hrefs = screen
      .getAllByRole("link")
      .map((link) => link.getAttribute("href"));
    expect(hrefs).toContain(verifiedUrl);
    expect(hrefs).not.toContain(staleUrl);
    expect(hrefs).not.toContain(reportedUrl);
    expect(hrefs).not.toContain(missingUrl);
    expect(screen.queryByText("Episode 5")).not.toBeInTheDocument();
    expect(screen.queryByText("Episode 6")).not.toBeInTheDocument();
    expect(screen.queryByText("Episode 7")).not.toBeInTheDocument();
  });

  it("keeps a verified episode rental inside the episode section only", async () => {
    nav.season = "2";
    const rentUrl = "https://store.example/rent/1396/s2e6";
    mockFetchRoutes({
      "/api/preferences/": () => response({ body: preferencesBody }),
      "/api/v2/unofficial/movie/1396/offers/?content_type=series": () =>
        response({ body: unofficialBody }),
      "/api/prime/series/1396/?season=2": () =>
        response({
          body: {
            ...seriesBodyWithSeasons,
            offers: [],
            selected_season: 2,
            episode_offers: [
              {
                ...verifiedEpisodeOffer(2, 6, rentUrl, "NL", "Synthetic Store"),
                offer_type: "rent",
                requires_payment: true,
                is_accessible: true,
                entitlement: {
                  verdict: "RENT_OR_BUY",
                  reason: "RENTAL",
                  provider: "synthetic-store",
                  offer_type: "rent",
                  offer_country: "NL",
                  evidence_state: "verified",
                  caveats: [],
                },
              },
            ],
          },
        }),
    });

    render(
      React.createElement(SeriesDetailPage, { params: { tmdb_id: "1396" } })
    );

    const episodeHeading = await screen.findByRole("heading", {
      name: "Episode-level availability",
    });
    const episodeSection = episodeHeading.closest("section");
    expect(episodeSection).toBeTruthy();
    const rentLink = within(episodeSection as HTMLElement).getByRole("link", {
      name: "Rent",
    });
    expect(rentLink).toHaveAttribute("href", rentUrl);
    expect(
      within(episodeSection as HTMLElement).getAllByText("Rent").length
    ).toBeGreaterThan(0);
    const seasonSection = screen
      .getByRole("heading", {
        name: "Streaming Availability & Language Matches",
      })
      .closest("section");
    expect(
      within(seasonSection as HTMLElement).queryByText("Rent")
    ).not.toBeInTheDocument();
    expect(
      screen.queryByRole("heading", { name: "Rent or Buy" })
    ).not.toBeInTheDocument();
  });

  const titleLevelScenarios = [
    {
      name: "available",
      watchability: {
        status: "available",
        status_label: "Available on Prime Video",
        status_symbol: "✅",
        explanation: ["A source reports this title is available."],
      },
      availability: {
        state: "available",
        reason: "resolved",
        resolved_sources: ["prime"],
        unresolved_sources: [],
        sources: [],
        evidence: "title_signal",
        available_on: ["prime"],
        title_signals: [
          { provider: "prime", source: "prime", trusted: true },
        ],
      },
      contradictoryCopy: [
        "Available on Prime Video",
        "A source reports this title is available.",
        "Available — but not on a service we can show.",
        "Reported available — no current offer to show.",
      ],
    },
    {
      name: "unknown",
      watchability: {
        status: "unknown",
        status_label: "Availability unknown",
        status_symbol: "⚪",
        explanation: ["No source has resolved this title yet."],
      },
      availability: {
        state: "unknown",
        reason: "not_checked",
        resolved_sources: [],
        unresolved_sources: ["prime"],
        sources: [],
      },
      contradictoryCopy: [
        "Availability unknown",
        "No source has resolved this title yet.",
        "Availability not known yet.",
      ],
    },
    {
      name: "unavailable",
      watchability: {
        status: "unavailable",
        status_label: "Unavailable across your services",
        status_symbol: "⛔",
        explanation: ["Checked all sources; nothing is available."],
      },
      availability: {
        state: "unavailable",
        reason: "resolved",
        resolved_sources: ["prime"],
        unresolved_sources: [],
        sources: [],
      },
      contradictoryCopy: [
        "Unavailable across your services",
        "Checked all sources; nothing is available.",
        "Not currently available on your subscribed streaming services.",
      ],
    },
  ];

  for (const scenario of titleLevelScenarios) {
    for (const refreshPending of [false, true]) {
      it(`F1: episode-only offers override ${scenario.name} title availability${
        refreshPending ? " while refresh is pending" : ""
      }`, async () => {
        nav.season = "1";
        const episodeUrl = `https://example.com/s1e1-${scenario.name}-${
          refreshPending ? "pending" : "settled"
        }`;
        const wrongSeasonUrl = "https://example.com/s2e9-wrong-season";
        const fetchMock = mockFetchRoutes({
          "/api/preferences/": () => response({ body: preferencesBody }),
          "/api/v2/unofficial/movie/1396/offers/?content_type=series": () =>
            response({ body: unofficialBody }),
          "/api/prime/series/1396/?season=1": () =>
            response({
              body: {
                ...seriesBodyWithSeasons,
                offers: [],
                selected_season: 1,
                episode_offers: [
                  verifiedEpisodeOffer(1, 1, episodeUrl, "US", "Netflix"),
                  verifiedEpisodeOffer(2, 9, wrongSeasonUrl, "US", "Netflix"),
                ],
                watchability: scenario.watchability,
                availability: scenario.availability,
                refresh_pending: refreshPending,
              },
            }),
        });

        render(
          React.createElement(SeriesDetailPage, { params: { tmdb_id: "1396" } })
        );

        expect(
          await screen.findByText("Full-season availability unconfirmed")
        ).toBeInTheDocument();
        expect(fetchMock).toHaveBeenCalledWith(
          "/api/prime/series/1396/?season=1"
        );

        for (const copy of scenario.contradictoryCopy) {
          expect(screen.queryByText(copy)).not.toBeInTheDocument();
        }
        expect(
          screen.queryByTestId("availability-state")
        ).not.toBeInTheDocument();
        expect(
          screen.queryByText("Checking availability…")
        ).not.toBeInTheDocument();
        expect(
          screen.queryByText(/This title has no local availability yet/)
        ).not.toBeInTheDocument();

        expect(screen.getByText("Episode 1")).toBeInTheDocument();
        const episodeLink = screen
          .getAllByRole("link")
          .find((link) => link.getAttribute("href") === episodeUrl);
        expect(episodeLink).toBeTruthy();
        expect(episodeLink).toHaveAttribute("href", episodeUrl);
        expect(
          screen
            .getAllByRole("link")
            .some((link) => link.getAttribute("href") === wrongSeasonUrl)
        ).toBe(false);
        expect(screen.queryByText("Episode 9")).not.toBeInTheDocument();
        expect(screen.queryByText("Best Match")).not.toBeInTheDocument();

        if (refreshPending) {
          expect(
            screen.getByText("Checking full-season availability…")
          ).toBeInTheDocument();
        }
      });
    }
  }

  it("omits episode offers without a URL instead of using a fallback", async () => {
    nav.season = "2";
    const validUrl = "https://example.com/s2e4";
    const fetchMock = mockFetchRoutes({
      "/api/preferences/": () => response({ body: preferencesBody }),
      "/api/v2/unofficial/movie/1396/offers/?content_type=series": () =>
        response({ body: unofficialBody }),
      "/api/prime/series/1396/?season=2": () =>
        response({
          body: {
            ...seriesBodyWithSeasons,
            offers: [],
            selected_season: 2,
            episode_offers: [
              verifiedEpisodeOffer(2, 4, validUrl, "US", "Netflix"),
              {
                ...verifiedEpisodeOffer(2, 5, "", "US", "Netflix"),
                url: undefined,
              },
              verifiedEpisodeOffer(
                1,
                9,
                "https://example.com/s1e9",
                "US",
                "Netflix"
              ),
            ],
          },
        }),
    });

    render(
      React.createElement(SeriesDetailPage, { params: { tmdb_id: "1396" } })
    );

    expect(await screen.findByText("Episode 4")).toBeInTheDocument();
    expect(screen.getByText("Episode-level availability")).toBeInTheDocument();
    const externalHrefs = screen
      .getAllByRole("link")
      .map((link) => link.getAttribute("href"))
      .filter((href): href is string => !!href && href.startsWith("http"));
    expect(externalHrefs.length).toBeGreaterThan(0);
    expect(externalHrefs.every((href) => href === validUrl)).toBe(true);
    expect(screen.queryByText("Episode 5")).not.toBeInTheDocument();
    expect(screen.queryByText("Episode 9")).not.toBeInTheDocument();
    expect(screen.queryByText("Best Match")).not.toBeInTheDocument();
    expect(fetchMock).toHaveBeenCalledWith(
      "/api/prime/series/1396/?season=2"
    );
  });

  it("keeps multiple episodes from the same provider as distinct rows", async () => {
    nav.season = "2";
    const episode2Url = "https://example.com/s2e2";
    const episode3Url = "https://example.com/s2e3";
    mockFetchRoutes({
      "/api/preferences/": () => response({ body: preferencesBody }),
      "/api/v2/unofficial/movie/1396/offers/?content_type=series": () =>
        response({ body: unofficialBody }),
      "/api/prime/series/1396/?season=2": () =>
        response({
          body: {
            ...seriesBodyWithSeasons,
            offers: [],
            selected_season: 2,
            episode_offers: [
              verifiedEpisodeOffer(2, 2, episode2Url, "US", "Netflix"),
              verifiedEpisodeOffer(2, 3, episode3Url, "US", "Netflix"),
            ],
          },
        }),
    });

    render(
      React.createElement(SeriesDetailPage, { params: { tmdb_id: "1396" } })
    );

    expect(await screen.findByText("Episode 2")).toBeInTheDocument();
    expect(screen.getByText("Episode 3")).toBeInTheDocument();
    expect(
      screen.getByRole("heading", { name: "Episode-level availability" })
    ).toBeInTheDocument();
    const hrefs = screen
      .getAllByRole("link")
      .map((link) => link.getAttribute("href"));
    expect(hrefs).toContain(episode2Url);
    expect(hrefs).toContain(episode3Url);
    expect(episode2Url).not.toBe(episode3Url);
  });

  it("F2: drops the previous market's episode link while pending, then shows only the new market", async () => {
    nav.season = "1";
    nav.country = "US";
    const usUrl = "https://example.com/us-s1e1";
    const gbUrl = "https://example.com/gb-s1e1";
    let resolveGb!: (value: ReturnType<typeof response>) => void;
    const gbPromise = new Promise<ReturnType<typeof response>>((resolve) => {
      resolveGb = resolve;
    });
    const fetchMock = mockFetchRoutes({
      "/api/preferences/": () => response({ body: preferencesBody }),
      "/api/v2/unofficial/movie/1396/offers/?content_type=series": () =>
        response({ body: unofficialBody }),
      "/api/prime/series/1396/?current_country=US&season=1": () =>
        response({
          body: {
            ...seriesBodyWithSeasons,
            offers: [],
            selected_season: 1,
            episode_offers: [
              verifiedEpisodeOffer(1, 1, usUrl, "US", "Netflix"),
            ],
          },
        }),
      "/api/prime/series/1396/?current_country=GB&season=1": () => gbPromise,
    });

    const { rerender } = render(
      React.createElement(SeriesDetailPage, { params: { tmdb_id: "1396" } })
    );

    expect(await screen.findByText("Episode 1")).toBeInTheDocument();
    await waitFor(() => {
      const externalHrefs = screen
        .getAllByRole("link")
        .map((link) => link.getAttribute("href"))
        .filter((href): href is string => !!href && href.startsWith("http"));
      expect(externalHrefs).toContain(usUrl);
      expect(externalHrefs).not.toContain(gbUrl);
    });
    expect(fetchMock).toHaveBeenCalledWith(
      "/api/prime/series/1396/?current_country=US&season=1"
    );

    nav.country = "GB";
    rerender(
      React.createElement(SeriesDetailPage, { params: { tmdb_id: "1396" } })
    );

    await waitFor(() =>
      expect(fetchMock).toHaveBeenCalledWith(
        "/api/prime/series/1396/?current_country=GB&season=1"
      )
    );
    expect(
      screen
        .getAllByRole("link")
        .some((link) => link.getAttribute("href") === usUrl)
    ).toBe(false);
    expect(screen.queryByText("Episode 1")).not.toBeInTheDocument();

    resolveGb(
      response({
        body: {
          ...seriesBodyWithSeasons,
          offers: [],
          selected_season: 1,
          episode_offers: [
            verifiedEpisodeOffer(1, 1, gbUrl, "GB", "Netflix"),
          ],
        },
      })
    );

    expect(await screen.findByText("Episode 1")).toBeInTheDocument();
    await waitFor(() => {
      const externalHrefs = screen
        .getAllByRole("link")
        .map((link) => link.getAttribute("href"))
        .filter((href): href is string => !!href && href.startsWith("http"));
      expect(externalHrefs).toContain(gbUrl);
      expect(externalHrefs).not.toContain(usUrl);
      expect(externalHrefs.every((href) => href === gbUrl)).toBe(true);
    });
    expect(
      screen
        .getAllByRole("link")
        .some((link) => link.getAttribute("href") === usUrl)
    ).toBe(false);
  });

  it("keeps a slow market load authoritative when retained data was refresh-pending", async () => {
    vi.useFakeTimers();
    nav.season = "1";
    nav.country = "US";
    const usUrl = "https://example.com/slow-us-episode";
    const gbUrl = "https://example.com/slow-gb-episode";
    const payload = (country: string, url: string, pending: boolean) => response({
      body: {
        ...seriesBodyWithSeasons,
        offers: [],
        selected_season: 1,
        refresh_pending: pending,
        episode_offers: [verifiedEpisodeOffer(1, 1, url, country)],
      },
    });
    let resolveMarket!: (value: ReturnType<typeof response>) => void;
    const deferred = new Promise<ReturnType<typeof response>>((resolve) => {
      resolveMarket = resolve;
    });
    let gbRequests = 0;
    mockFetchRoutes({
      "/api/preferences/": () => response({ body: preferencesBody }),
      "/api/v2/unofficial/movie/1396/offers/?content_type=series": () => response({ body: unofficialBody }),
      "/api/prime/series/1396/?current_country=US&season=1": () => payload("US", usUrl, true),
      "/api/prime/series/1396/?current_country=GB&season=1": () => {
        gbRequests++;
        return gbRequests === 1 ? deferred : Promise.reject(new Error("poll failed"));
      },
    });
    const view = render(React.createElement(SeriesDetailPage, { params: { tmdb_id: "1396" } }));
    try {
      await act(async () => {});
      expect(screen.getAllByRole("link").some((link) => link.getAttribute("href") === usUrl)).toBe(true);
      await act(async () => {
        nav.country = "GB";
        view.rerender(React.createElement(SeriesDetailPage, { params: { tmdb_id: "1396" } }));
      });
      expect(screen.getByText("Updating season availability…")).toBeInTheDocument();
      expect(screen.getAllByRole("link").some((link) => link.getAttribute("href") === usUrl)).toBe(false);
      // Market detail is slower than a polling interval; a stale US refresh
      // status must not let a failed GB poll invalidate the authoritative load.
      await act(async () => { await vi.advanceTimersByTimeAsync(4500); });
      await act(async () => { resolveMarket(payload("GB", gbUrl, false)); });
      expect(screen.queryByText("Updating season availability…")).not.toBeInTheDocument();
      expect(screen.getAllByRole("link").some((link) => link.getAttribute("href") === gbUrl)).toBe(true);
      expect(screen.getAllByRole("link").some((link) => link.getAttribute("href") === usUrl)).toBe(false);
      expect(gbRequests).toBe(1);
    } finally {
      view.unmount();
      vi.useRealTimers();
    }
  });

  it("uses single-flight polling and recovers after a rejection", async () => {
    vi.useFakeTimers();
    nav.season = "1";
    nav.country = "US";
    const initialUrl = "https://example.com/initial-episode";
    const finalUrl = "https://example.com/final-episode";
    const payload = (url: string, pending: boolean) => response({
      body: { ...seriesBodyWithSeasons, offers: [], selected_season: 1,
        refresh_pending: pending, episode_offers: [verifiedEpisodeOffer(1, 1, url)] },
    });
    let rejectPoll!: (error: Error) => void;
    const slowPoll = new Promise<ReturnType<typeof response>>((_resolve, reject) => { rejectPoll = reject; });
    let requests = 0;
    mockFetchRoutes({
      "/api/preferences/": () => response({ body: preferencesBody }),
      "/api/v2/unofficial/movie/1396/offers/?content_type=series": () => response({ body: unofficialBody }),
      "/api/prime/series/1396/?current_country=US&season=1": () => {
        requests++;
        if (requests === 1) return payload(initialUrl, true);
        if (requests === 2) return slowPoll;
        return payload(finalUrl, false);
      },
    });
    const view = render(React.createElement(SeriesDetailPage, { params: { tmdb_id: "1396" } }));
    try {
      await act(async () => {});
      expect(requests).toBe(1);
      await act(async () => { await vi.advanceTimersByTimeAsync(12000); });
      expect(requests).toBe(2); // one pending poll across three ticks
      await act(async () => { rejectPoll(new Error("poll failed")); });
      await act(async () => { await vi.advanceTimersByTimeAsync(4000); });
      expect(requests).toBe(3);
      const links = screen.getAllByRole("link").map((link) => link.getAttribute("href"));
      expect(links).toContain(finalUrl);
      expect(links).not.toContain(initialUrl);
      expect(screen.queryByText("Updating season availability…")).not.toBeInTheDocument();
    } finally { view.unmount(); vi.useRealTimers(); }
  });

  it("ignores an out-of-order poll success from the previous market", async () => {
    vi.useFakeTimers();
    nav.season = "1";
    nav.country = "US";
    const usUrl = "https://example.com/initial-us";
    const lateUrl = "https://example.com/late-us";
    const gbUrl = "https://example.com/final-gb";
    const payload = (country: string, url: string, pending: boolean) => response({
      body: { ...seriesBodyWithSeasons, offers: [], selected_season: 1,
        refresh_pending: pending, episode_offers: [verifiedEpisodeOffer(1, 1, url, country)] },
    });
    let resolvePoll!: (value: ReturnType<typeof response>) => void;
    const pendingPoll = new Promise<ReturnType<typeof response>>((resolve) => { resolvePoll = resolve; });
    let usRequests = 0;
    mockFetchRoutes({
      "/api/preferences/": () => response({ body: preferencesBody }),
      "/api/v2/unofficial/movie/1396/offers/?content_type=series": () => response({ body: unofficialBody }),
      "/api/prime/series/1396/?current_country=US&season=1": () => ++usRequests === 1 ? payload("US", usUrl, true) : pendingPoll,
      "/api/prime/series/1396/?current_country=GB&season=1": () => payload("GB", gbUrl, false),
    });
    const view = render(React.createElement(SeriesDetailPage, { params: { tmdb_id: "1396" } }));
    try {
      await act(async () => {});
      await act(async () => { await vi.advanceTimersByTimeAsync(4000); });
      expect(usRequests).toBe(2);
      await act(async () => {
        nav.country = "GB";
        view.rerender(React.createElement(SeriesDetailPage, { params: { tmdb_id: "1396" } }));
      });
      await act(async () => { resolvePoll(payload("US", lateUrl, false)); });
      const links = screen.getAllByRole("link").map((link) => link.getAttribute("href"));
      expect(links).toContain(gbUrl);
      expect(links).not.toContain(usUrl);
      expect(links).not.toContain(lateUrl);
      expect(screen.queryByText("Updating season availability…")).not.toBeInTheDocument();
    } finally { view.unmount(); vi.useRealTimers(); }
  });

  it("defers a mutation reload until the pending market detail completes", async () => {
    nav.season = "1";
    nav.country = "US";
    let resolveMarket!: (value: ReturnType<typeof response>) => void;
    const deferred = new Promise<ReturnType<typeof response>>((resolve) => { resolveMarket = resolve; });
    let gbRequests = 0;
    const payload = (country: string, url: string, watchlisted = false) => response({
      body: { ...seriesBodyWithSeasons, offers: [], selected_season: 1,
        is_in_watchlist: watchlisted, episode_offers: [verifiedEpisodeOffer(1, 1, url, country)] },
    });
    mockFetchRoutes({
      "/api/preferences/": () => response({ body: preferencesBody }),
      "/api/v2/unofficial/movie/1396/offers/?content_type=series": () => response({ body: unofficialBody }),
      "/api/prime/series/1396/?current_country=US&season=1": () => payload("US", "https://example.com/us"),
      "/api/prime/series/1396/?current_country=GB&season=1": () => ++gbRequests === 1 ? deferred : payload("GB", "https://example.com/updated-gb", true),
      "/api/watchlist/add/": () => response({ body: { message: "added" } }),
    });
    const view = render(React.createElement(SeriesDetailPage, { params: { tmdb_id: "1396" } }));
    expect(await screen.findByText("Episode 1")).toBeInTheDocument();
    nav.country = "GB";
    await act(async () => { view.rerender(React.createElement(SeriesDetailPage, { params: { tmdb_id: "1396" } })); });
    await act(async () => { fireEvent.click(screen.getByRole("button", { name: /Add to Watchlist/i })); });
    expect(gbRequests).toBe(1);
    expect(screen.getByText("Updating season availability…")).toBeInTheDocument();
    await act(async () => { resolveMarket(payload("GB", "https://example.com/stale-gb")); });
    expect(gbRequests).toBe(2);
    expect(screen.queryByText("Updating season availability…")).not.toBeInTheDocument();
    const links = screen.getAllByRole("link").map((link) => link.getAttribute("href"));
    expect(links).toContain("https://example.com/updated-gb");
    expect(links).not.toContain("https://example.com/stale-gb");
  });

  it("auto-selects and labels a lone season", async () => {
    const fetchMock = mockFetch([
      { body: preferencesBody },
      { body: { ...seriesBodyWithSeasons, seasons: [seasons[0]], selected_season: null } },
      { body: unofficialBody },
      { body: { ...seriesBodyWithSeasons, seasons: [seasons[0]], selected_season: 1 } },
    ]);

    render(React.createElement(SeriesDetailPage, { params: { tmdb_id: "1396" } }));

    expect(await screen.findByText("Season 1")).toBeInTheDocument();
    expect(screen.queryByRole("combobox")).not.toBeInTheDocument();
    await waitFor(() =>
      expect(fetchMock).toHaveBeenCalledWith("/api/prime/series/1396/?season=1")
    );
    // Still show-level first, then narrowed to the only season there is.
    expect(fetchMock.mock.calls[1][0]).toBe("/api/prime/series/1396/");
  });

  it("clears a season the series does not have", async () => {
    nav.season = "99";
    const fetchMock = mockFetch([
      { body: preferencesBody },
      { body: { ...seriesBodyWithSeasons, offers: [], selected_season: 99 } },
      { body: unofficialBody },
      { body: seriesBodyWithSeasons },
    ]);

    render(React.createElement(SeriesDetailPage, { params: { tmdb_id: "1396" } }));

    const select = (await screen.findByRole("combobox", { name: "Season" })) as HTMLSelectElement;
    expect(select).toHaveValue("");
    await waitFor(() =>
      expect(fetchMock).toHaveBeenCalledWith("/api/prime/series/1396/")
    );
  });
});

describe("fetchPrimeSeriesOffers season parameter", () => {
  beforeEach(() => {
    vi.unstubAllGlobals();
  });

  it("composes the country and season query parameters", async () => {
    const fetchMock = mockFetch([{ body: seriesBodyWithSeasons }]);

    await fetchPrimeSeriesOffers(1396, "JP", 2);

    expect(fetchMock).toHaveBeenCalledWith(
      "/api/prime/series/1396/?current_country=JP&season=2"
    );
  });

  it("omits both parameters when neither is given", async () => {
    const fetchMock = mockFetch([{ body: seriesBodyWithSeasons }]);

    await fetchPrimeSeriesOffers(1396, undefined, null);

    expect(fetchMock).toHaveBeenCalledWith("/api/prime/series/1396/");
  });
});
