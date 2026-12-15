import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import HomePage from "@/app/page";
import MovieDetailPage from "@/app/movie/[tmdb_id]/page";
import SeriesDetailPage from "@/app/tv/[tmdb_id]/page";

const push = vi.hoisted(() => vi.fn());
vi.mock("next/navigation", () => ({
  useRouter: () => ({ push }),
  useSearchParams: () => new URLSearchParams(),
}));

afterEach(() => {
  vi.unstubAllGlobals();
  push.mockReset();
});

function response(body: unknown, status = 200) {
  return { ok: status < 400, status, json: async () => body };
}

describe.each([
  { kind: "movie", path: "movie", id: 10719, title: "Elf", year: 2003, Page: MovieDetailPage },
  { kind: "series", path: "tv", id: 1396, title: "Breaking Bad", year: 2008, Page: SeriesDetailPage },
] as const)("$kind search and detail", ({ kind, path, id, title, year, Page }) => {
  const overview = `${title} overview`;
  const entry = { tmdb_id: id, title, year, content_type: kind };
  const metadata = { [kind]: { ...entry, id: null, overview } };
  const offersPath = `/api/prime/${kind}/${id}/`;
  const metadataPath = `${offersPath}metadata/`;
  const scraperPath = `/api/v2/unofficial/movie/${id}/offers/`;
  const unavailable = {
    state: "unavailable", reason: "resolved", resolved_sources: [], unresolved_sources: [], sources: [],
  };

  function mockDetail(offers: ReturnType<typeof response>, scraper = response({ offers: [] })) {
    const fetchMock = vi.fn(async (url: string) => {
      const { pathname } = new URL(url, "http://localhost");
      if (pathname === "/api/search/") return response({ results: [entry] });
      if (pathname === offersPath) return offers;
      if (pathname === metadataPath) return response(metadata);
      if (pathname === scraperPath) return scraper;
      return response({ results: [] });
    });
    vi.stubGlobal("fetch", fetchMock);
    return fetchMock;
  }

  it("opens a search result and shows metadata while availability is unknown", async () => {
    const fetchMock = mockDetail(response({ ...metadata, offers: [], availability: { state: "unknown" } }));
    const home = render(<HomePage />);
    fireEvent.change(screen.getByPlaceholderText(/search for a movie or tv/i), {
      target: { value: title },
    });
    fireEvent.click(await screen.findByRole("button", { name: new RegExp(title) }));
    expect(push).toHaveBeenCalledWith(`/${path}/${id}`);
    home.unmount();

    render(<Page params={{ tmdb_id: String(id) }} />);
    expect(await screen.findByRole("heading", { name: new RegExp(title) })).toBeVisible();
    expect(screen.getByText(overview)).toBeVisible();
    expect(screen.getByText("Availability not known yet.")).toBeVisible();
    expect(screen.queryByRole("button", { name: /refresh availability/i })).not.toBeInTheDocument();
    expect(fetchMock).toHaveBeenCalledWith(`${scraperPath}?content_type=${kind}`);
    expect(fetchMock).not.toHaveBeenCalledWith(metadataPath);
  });

  it("renders checked availability with no offers distinctly", async () => {
    mockDetail(response({ [kind]: { ...entry, id: 7, overview }, offers: [], availability: unavailable }));
    render(<Page params={{ tmdb_id: String(id) }} />);
    expect(await screen.findByText("Not currently available on your subscribed streaming services.")).toBeVisible();
    expect(screen.getByText(overview)).toBeVisible();
    expect(screen.queryByText("Availability not known yet.")).not.toBeInTheDocument();
  });

  it("shows a loading state while the title and offers are pending", () => {
    vi.stubGlobal("fetch", vi.fn(() => new Promise(() => {})));
    render(<Page params={{ tmdb_id: String(id) }} />);
    expect(screen.getByText(/loading (movie|series) details & availability/i)).toBeVisible();
  });

  it("shows a title-not-found response without treating it as an offers error", async () => {
    const fetchMock = mockDetail(response({ code: "title_not_found" }, 404));
    render(<Page params={{ tmdb_id: String(id) }} />);
    expect(await screen.findByText(kind === "movie" ? "Movie not found." : "Series not found.")).toBeVisible();
    expect(screen.queryByTestId("availability-state")).not.toBeInTheDocument();
    expect(fetchMock).not.toHaveBeenCalledWith(metadataPath);
  });

  it.each([404, 500])("retains title metadata when the offers endpoint fails with %s", async (status) => {
    const fetchMock = mockDetail(response({}, status));
    render(<Page params={{ tmdb_id: String(id) }} />);
    expect(await screen.findByRole("heading", { name: new RegExp(title) })).toBeVisible();
    expect(screen.getByText(overview)).toBeVisible();
    expect(screen.getByText(`Failed to load offers (${status})`)).toBeVisible();
    expect(screen.queryByTestId("availability-state")).not.toBeInTheDocument();
    expect(fetchMock).toHaveBeenCalledWith(metadataPath);
  });

  it("retains the title when the scraper lookup fails", async () => {
    mockDetail(response({ ...metadata, offers: [], availability: { state: "unknown" } }), response({}, 500));
    render(<Page params={{ tmdb_id: String(id) }} />);
    expect(await screen.findByText("Could not load scraper offers.")).toBeVisible();
    expect(screen.getByText(overview)).toBeVisible();
    expect(screen.getByText("Availability not known yet.")).toBeVisible();
  });
});
