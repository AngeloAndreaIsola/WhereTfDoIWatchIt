import { render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import HomePage from "@/app/page";

const location = vi.hoisted(() => ({
  currentCountry: "IT",
  loading: false,
  error: null as string | null,
}));

vi.mock("@/components/CurrentLocationProvider", () => ({
  useCurrentLocation: () => ({ ...location, setCurrentCountry: async () => {} }),
}));
vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn() }),
  useSearchParams: () => new URLSearchParams(),
}));

beforeEach(() => {
  Object.assign(location, { currentCountry: "IT", loading: false, error: null });
});
afterEach(() => vi.unstubAllGlobals());

function row(title: string, contentType: "movie" | "series", status: string) {
  return {
    id: 1,
    tmdb_id: 42,
    content_type: contentType,
    title,
    year: 2000,
    poster_path: "/poster.jpg",
    genres: [],
    tmdb_rating: null,
    watchability: { status },
  };
}

function response(results: unknown[], status = 200) {
  return { ok: status < 400, status, json: async () => ({ results, count: results.length }) };
}

type Handler = (params: URLSearchParams, signal?: AbortSignal) => Promise<unknown> | unknown;

function mockHomepage(handler: Handler) {
  const fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
    const { pathname, searchParams } = new URL(url, "http://localhost");
    if (pathname === "/api/homepage/") return handler(searchParams, init?.signal ?? undefined);
    return response([]);
  });
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

const urls = (fetchMock: ReturnType<typeof mockHomepage>) => fetchMock.mock.calls.map(([url]) => url);

describe("watchable homepage", () => {
  it("shows only eligible, type-matched rows with typed links and no popular calls", async () => {
    const fetchMock = mockHomepage((params) =>
      response(
        params.get("content_type") === "movie"
          ? [
              row("Here Movie", "movie", "watchable_here"),
              row("Rental Movie", "movie", "purchase_only"),
              row("Unknown Movie", "movie", "unknown"),
              row("Wrong Type", "series", "watchable_here"),
            ]
          : [row("Vpn Series", "series", "watchable_vpn")],
      ),
    );
    render(<HomePage />);

    expect(await screen.findByRole("link", { name: /Here Movie/ })).toHaveAttribute("href", "/movie/42");
    expect(await screen.findByRole("link", { name: /Vpn Series/ })).toHaveAttribute("href", "/tv/42");
    expect(screen.getByText("Watchable in IT")).toBeVisible();
    expect(screen.getByText("Watchable with VPN")).toBeVisible();
    expect(screen.queryByText(/Rental Movie|Unknown Movie|Wrong Type/)).not.toBeInTheDocument();
    expect(urls(fetchMock)).toContain("/api/homepage/?content_type=movie&page_size=24&current_country=IT");
    expect(urls(fetchMock)).toContain("/api/homepage/?content_type=series&page_size=48&current_country=IT");
    expect(urls(fetchMock).some((url) => url.includes("popular"))).toBe(false);
  });

  it("keeps one lane when the other fails", async () => {
    mockHomepage((params) =>
      params.get("content_type") === "movie" ? response([], 500) : response([row("Good Series", "series", "watchable_here")]),
    );
    render(<HomePage />);

    const movies = screen.getByRole("region", { name: "Watchable Movies" });
    expect(await within(movies).findByRole("alert")).toHaveTextContent("Failed to load watchable titles (500)");
    expect(await screen.findByRole("link", { name: /Good Series/ })).toBeVisible();
  });

  it.each([
    { loading: true, currentCountry: "" },
    { loading: false, currentCountry: "" },
  ])("does not request titles without a location (loading: $loading)", (state) => {
    Object.assign(location, state);
    const fetchMock = mockHomepage(() => response([]));
    render(<HomePage />);

    expect(screen.queryByRole("region", { name: "Watchable Movies" })).not.toBeInTheDocument();
    expect(urls(fetchMock).some((url) => url.startsWith("/api/homepage/"))).toBe(false);
  });

  it("aborts and discards results for a previous country", async () => {
    const stale: Array<{ signal?: AbortSignal; resolve: (value: unknown) => void }> = [];
    mockHomepage((params, signal) => {
      if (params.get("current_country") === "IT") {
        return new Promise((resolve) => stale.push({ signal, resolve }));
      }
      return response([]);
    });
    const view = render(<HomePage />);

    location.currentCountry = "FR";
    view.rerender(<HomePage />);
    expect(await screen.findByText("No watchable movies found for FR.")).toBeVisible();
    expect(stale).toHaveLength(2);
    expect(stale.every(({ signal }) => signal?.aborted)).toBe(true);

    stale.forEach(({ resolve }) => resolve(response([row("Old Title", "movie", "watchable_here")])));
    await new Promise((resolve) => setTimeout(resolve, 0));
    expect(screen.queryByText("Old Title")).not.toBeInTheDocument();
  });
});
