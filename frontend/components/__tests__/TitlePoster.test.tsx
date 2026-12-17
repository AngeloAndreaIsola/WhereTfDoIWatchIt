import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { PosterInventory } from "../PosterInventory";
import TitlePoster from "../TitlePoster";

const battleRoyale = { tmdbId: 3176, contentType: "movie", title: "Battle Royale" };
const secretary = { tmdbId: 11013, contentType: "movie", title: "Secretary" };

function image(path: string | null, status = 200) {
  return Response.json({ poster_path: path }, { status });
}

function pageTitles(start: number, count: number) {
  return Array.from({ length: count }, (_, index) => ({
    tmdb_id: start + index, content_type: "movie", title: `Title ${start + index}`,
  }));
}

function posterPage(titles: ReturnType<typeof pageTitles>, active = true) {
  return (
    <PosterInventory titles={titles} active={active}>
      {titles.map((title) => (
        <TitlePoster key={title.tmdb_id} tmdbId={title.tmdb_id} contentType={title.content_type} title={title.title} />
      ))}
    </PosterInventory>
  );
}

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

describe("TitlePoster", () => {
  it("updates a missing poster on initial load and when the page changes", async () => {
    const fetcher = vi.fn().mockResolvedValueOnce(image("/battle.jpg"))
      .mockResolvedValueOnce(image("/secretary.jpg"));
    vi.stubGlobal("fetch", fetcher);

    const { rerender } = render(<TitlePoster {...battleRoyale} />);
    expect(screen.getByText("No Poster")).toBeInTheDocument();
    expect(await screen.findByAltText("Battle Royale")).toHaveAttribute("src", expect.stringContaining("/battle.jpg"));
    expect(fetcher).toHaveBeenCalledTimes(1);

    rerender(<TitlePoster {...secretary} />);
    expect(await screen.findByAltText("Secretary")).toHaveAttribute("src", expect.stringContaining("/secretary.jpg"));
    expect(fetcher.mock.calls.map(([url]) => url)).toEqual(["/api/movie/3176/poster/", "/api/movie/11013/poster/"]);
  });

  it("deduplicates duplicate cards and serializes distinct movie and series identities", async () => {
    let resolveFirst: (response: Response) => void = () => {};
    const movie = { tmdbId: 10, contentType: "movie", title: "Movie" };
    const series = { tmdbId: 10, contentType: "series", title: "Series" };
    const fetcher = vi.fn()
      .mockImplementationOnce(() => new Promise<Response>((resolve) => { resolveFirst = resolve; }))
      .mockResolvedValueOnce(image("/secretary.jpg"));
    vi.stubGlobal("fetch", fetcher);

    render(<><TitlePoster {...movie} /><TitlePoster {...movie} /><TitlePoster {...series} /></>);
    await waitFor(() => expect(fetcher).toHaveBeenCalledTimes(1));
    resolveFirst(image("/battle.jpg"));

    expect(await screen.findAllByAltText("Movie")).toHaveLength(2);
    await screen.findByAltText("Series");
    expect(fetcher.mock.calls.map(([, options]) => JSON.parse(options.body).content_type)).toEqual(["movie", "series"]);
  });

  it("attempts all 70 active titles, admitting deferred requests as slots open", async () => {
    let finishFirst: (response: Response) => void = () => {};
    const fetcher = vi.fn()
      .mockImplementationOnce(() => new Promise<Response>((resolve) => { finishFirst = resolve; }))
      .mockResolvedValue(image(null));
    vi.stubGlobal("fetch", fetcher);
    const titles = pageTitles(50_000, 70);
    render(posterPage(titles));
    await waitFor(() => expect(fetcher).toHaveBeenCalledTimes(1));
    finishFirst(image(null));
    await waitFor(() => expect(fetcher.mock.calls.map(([url]) => url)).toEqual(
      titles.map(({ tmdb_id }) => `/api/movie/${tmdb_id}/poster/`),
    ));
  });

  it("discards queued and deferred titles when navigating off a loaded page", async () => {
    let finishFirst: (response: Response) => void = () => {};
    const fetcher = vi.fn()
      .mockImplementationOnce(() => new Promise<Response>((resolve) => { finishFirst = resolve; }))
      .mockResolvedValue(image("/current-page.jpg"));
    vi.stubGlobal("fetch", fetcher);
    const previous = pageTitles(51_000, 70);
    const current = pageTitles(52_000, 1);
    const view = render(posterPage(previous));
    await waitFor(() => expect(fetcher).toHaveBeenCalledTimes(1));

    view.rerender(posterPage(previous, false));
    view.rerender(posterPage(current));
    finishFirst(image(null));

    await screen.findByAltText(current[0].title);
    expect(fetcher.mock.calls.map(([url]) => url)).toEqual([
      "/api/movie/51000/poster/", "/api/movie/52000/poster/",
    ]);
  });

  it("leaves a valid poster alone and gives a broken saved poster one fallback attempt", async () => {
    const fetcher = vi.fn().mockResolvedValue(image("/replacement.jpg"));
    vi.stubGlobal("fetch", fetcher);

    const yiYi = { tmdbId: 25538, contentType: "movie", title: "Yi Yi" };
    const view = render(<TitlePoster {...yiYi} posterPath="/saved.jpg" />);
    const saved = screen.getByAltText("Yi Yi");
    expect(saved).toHaveAttribute("src", expect.stringContaining("/saved.jpg"));
    expect(fetcher).not.toHaveBeenCalled();

    fireEvent.error(saved);
    await waitFor(() => expect(screen.getByAltText("Yi Yi")).toHaveAttribute("src", expect.stringContaining("/replacement.jpg")));
    fireEvent.error(screen.getByAltText("Yi Yi"));
    expect(screen.getByText("No Poster")).toBeInTheDocument();

    view.unmount();
    const restored = render(<TitlePoster {...yiYi} posterPath="/saved.jpg" />);
    expect(screen.getByText("No Poster")).toBeInTheDocument();
    restored.rerender(<TitlePoster {...yiYi} posterPath="/replacement.jpg" />);
    expect(screen.getByText("No Poster")).toBeInTheDocument();
    await act(async () => {});
    expect(fetcher).toHaveBeenCalledTimes(1);
  });

  it("rejects a response pointing to the same broken image and negatively caches it", async () => {
    const fetcher = vi.fn().mockResolvedValue(image("/same.jpg"));
    vi.stubGlobal("fetch", fetcher);
    const poster = {
      tmdbId: 11,
      contentType: "movie",
      title: "Broken poster",
      posterPath: "https://image.tmdb.org/t/p/w500/same.jpg",
    };
    const view = render(<TitlePoster {...poster} />);
    fireEvent.error(screen.getByAltText(poster.title));
    await act(async () => {});
    expect(screen.getByText("No Poster")).toBeInTheDocument();
    view.unmount();
    render(<TitlePoster {...poster} />);
    await act(async () => {});
    expect(screen.getByText("No Poster")).toBeInTheDocument();
    expect(fetcher).toHaveBeenCalledTimes(1);
  });

  it("honors cross-title Retry-After and resumes active work with bounded retries", async () => {
    vi.useFakeTimers({ toFake: ["Date", "setTimeout", "clearTimeout"] });
    vi.setSystemTime(new Date("2026-01-01T00:00:00Z"));
    const rateLimited = () => new Response(null, {
      status: 429, headers: { "Retry-After": new Date(Date.now() + 2_000).toUTCString() },
    });
    const fetcher = vi.fn()
      .mockImplementationOnce(rateLimited)
      .mockResolvedValueOnce(image("/after-cooldown.jpg"))
      .mockImplementation(rateLimited);
    vi.stubGlobal("fetch", fetcher);
    render(
      <>
        <TitlePoster tmdbId={12} contentType="movie" title="Rate limited" />
        <TitlePoster tmdbId={13} contentType="movie" title="Waiting" />
      </>,
    );
    await act(async () => {});
    expect(fetcher).toHaveBeenCalledTimes(1);
    await act(async () => { await vi.advanceTimersByTimeAsync(1_000); });
    expect(fetcher).toHaveBeenCalledTimes(1);
    await act(async () => { await vi.advanceTimersByTimeAsync(10_000); });
    expect(screen.getByAltText("Waiting")).toBeInTheDocument();
    expect(screen.getByText("No Poster")).toBeInTheDocument();
    expect(fetcher.mock.calls.map(([url]) => url)).toEqual([
      "/api/movie/12/poster/", "/api/movie/13/poster/", "/api/movie/12/poster/", "/api/movie/12/poster/",
    ]);
  });

  it("keeps the fallback for unusable paths and never sends an unresolved title", async () => {
    const fetcher = vi.fn().mockResolvedValue(image(null));
    vi.stubGlobal("fetch", fetcher);

    const cards = <><TitlePoster {...battleRoyale} posterPath="invalid" /><TitlePoster title="Unknown" /></>;
    const view = render(cards);
    await waitFor(() => expect(fetcher).toHaveBeenCalledTimes(1));
    view.unmount();
    render(cards);
    await act(async () => {});
    expect(screen.getAllByText("No Poster")).toHaveLength(2);
    expect(fetcher).toHaveBeenCalledTimes(1);
  });

  it("hydrates typed scraper-only cards through the bounded shared queue", async () => {
    const fetcher = vi.fn().mockResolvedValue(image("/scraper-poster.jpg"));
    vi.stubGlobal("fetch", fetcher);
    const scraperCard = {
      source: "scraper" as const, title: "A Scraped Film", year: 2004, content_type: "movie",
    };
    render(
      <>
        <TitlePoster title="A Scraped Film" contentType="movie" posterPath="invalid-one" scraperCard={scraperCard} />
        <TitlePoster title="a   scraped film" contentType="movie" posterPath="invalid-two" scraperCard={{ ...scraperCard, title: "a   scraped film" }} />
      </>,
    );
    await screen.findByAltText("A Scraped Film");
    await screen.findByAltText("a scraped film");
    await waitFor(() => expect(fetcher).toHaveBeenCalledTimes(1));
    expect(fetcher.mock.calls[0][0]).toBe("/api/scrapers/poster/");
    expect(JSON.parse(fetcher.mock.calls[0][1].body)).toEqual({
      source: "scraper", title: "A Scraped Film", year: 2004, content_type: "movie",
    });
  });

  it("negative-caches scraper-only poster misses", async () => {
    const fetcher = vi.fn().mockResolvedValue(image(null));
    vi.stubGlobal("fetch", fetcher);
    const scraperCard = {
      source: "scraper" as const, title: "No Poster Scraper Film", year: 1997, content_type: "series",
    };
    const card = <TitlePoster title={scraperCard.title} contentType="series" scraperCard={scraperCard} />;
    const view = render(card);
    await waitFor(() => expect(fetcher).toHaveBeenCalledTimes(1));
    view.unmount();
    render(card);
    await act(async () => {});
    expect(fetcher).toHaveBeenCalledTimes(1);
  });
});
