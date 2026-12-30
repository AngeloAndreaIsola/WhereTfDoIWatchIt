import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import MovieDetailPage from "@/app/movie/[tmdb_id]/page";
import SeriesDetailPage from "@/app/tv/[tmdb_id]/page";
import { invalidateCatalogCache, invalidateWatchlistCache } from "@/lib/navigationCache";

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn(), back: vi.fn(), replace: vi.fn() }),
  useSearchParams: () => new URLSearchParams(),
}));

vi.mock("@/lib/navigationCache", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/navigationCache")>()),
  invalidateCatalogCache: vi.fn(),
  invalidateWatchlistCache: vi.fn(),
}));

afterEach(() => {
  vi.unstubAllGlobals();
  vi.clearAllMocks();
});

const T0 = "2026-01-01T10:00:00Z";
const T1 = "2026-01-01T10:00:01Z";
const T2 = "2026-01-01T10:00:02Z";
const T3 = "2026-01-01T10:00:03Z";

function response(body: unknown, status = 200) {
  return { ok: status < 400, status, json: async () => body };
}
type MockResponse = ReturnType<typeof response>;

function deferred() {
  let resolve!: (value: MockResponse) => void;
  const promise = new Promise<MockResponse>((r) => { resolve = r; });
  return { promise, resolve };
}

/** Delivers a late answer and lets the page finish handling it. */
function settle(answer: ReturnType<typeof deferred>, value: MockResponse) {
  return act(async () => {
    answer.resolve(value);
    await answer.promise;
  });
}

describe.each([
  { kind: "movie", Page: MovieDetailPage },
  { kind: "series", Page: SeriesDetailPage },
] as const)("personal rating on the $kind page", ({ kind, Page }) => {
  function detail(id: number, userData: unknown, localId: number | null = id + 100) {
    return response({
      [kind]: {
        id: localId, tmdb_id: id, title: `Title ${id}`, year: 2000, content_type: kind,
        rating: 8.4, tmdb_rating: 8.4,
      },
      user_data: userData,
      offers: [],
      availability: { state: "unknown" },
    });
  }

  function mockApi(
    details: Record<number, () => MockResponse | Promise<MockResponse>>,
    rate: (id: number) => MockResponse | Promise<MockResponse> = () => response({}, 500),
    other: (pathname: string) => MockResponse | Promise<MockResponse> = () => response({ offers: [] }),
  ) {
    const fetchMock = vi.fn<(url: string, init?: RequestInit) => Promise<MockResponse>>(async (url) => {
      const { pathname } = new URL(url, "http://localhost");
      const rated = pathname.match(/^\/api\/rating\/(\d+)\/$/);
      if (rated) return rate(Number(rated[1]));
      const loaded = pathname.match(/^\/api\/prime\/\w+\/(\d+)\/$/);
      if (loaded) return details[Number(loaded[1])]();
      return other(pathname);
    });
    vi.stubGlobal("fetch", fetchMock);
    return {
      fetchMock,
      ratingCalls: () => fetchMock.mock.calls.filter(([url]) => url.startsWith("/api/rating/")),
    };
  }

  const page = (id: number) => <Page params={{ tmdb_id: String(id) }} />;
  const editor = () => screen.findByRole("group", { name: "Your personal rating, out of 10" });
  const score = (n: number) => screen.getByRole("button", { name: `Rate ${n} out of 10` });
  const clear = () => screen.getByRole("button", { name: "Clear your rating" });

  it("sets a rating without user_data and leaves the title unwatched", async () => {
    const { fetchMock, ratingCalls } = mockApi({ 1: () => detail(1, null) }, () =>
      response({ user_data: { is_watched: false, rating: 8, review: "", updated_at: T1 } }));
    render(page(1));
    expect(await editor()).toHaveTextContent("Your rating: not rated (out of 10)");

    await userEvent.click(score(8));

    expect(await screen.findByText("Your rating: 8 / 10")).toBeVisible();
    expect(score(8)).toHaveAttribute("aria-pressed", "true");
    expect(screen.getByText("Your rating was saved.")).toHaveAttribute("role", "status");
    expect(ratingCalls()).toEqual([[
      `/api/rating/1/?content_type=${kind}`,
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ rating: 8 }),
      },
    ]]);
    expect(fetchMock.mock.calls.filter(([url]) => /^\/api\/(un)?watched\//.test(url))).toHaveLength(0);
    expect(screen.queryByText("✓ Watched")).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: /mark as watched/i })).toBeVisible();
  });

  it("shows a half value untouched, then changes it by keyboard and shows the returned review", async () => {
    const { ratingCalls } = mockApi(
      { 1: () => detail(1, { is_watched: true, rating: 7.5, review: "Great", updated_at: T0 }) },
      () => response({ user_data: { is_watched: true, rating: 9, review: "Even better", updated_at: T1 } }),
    );
    render(page(1));
    expect(await editor()).toHaveTextContent("Your rating: 7.5 / 10");
    expect(within(await editor()).queryByRole("button", { pressed: true })).not.toBeInTheDocument();
    expect(ratingCalls()).toHaveLength(0);

    score(9).focus();
    await userEvent.keyboard("{Enter}");

    expect(await screen.findByText("Your rating: 9 / 10")).toBeVisible();
    expect(score(9)).toHaveFocus();
    expect(screen.getByText("✓ Watched")).toBeVisible();
    expect(screen.getByText(/Even better/)).toBeVisible();
    expect(screen.queryByText(/Great/)).not.toBeInTheDocument();
  });

  it.each([
    { name: "a kept row", answer: { is_watched: false, rating: null, review: "", updated_at: T1 } },
    { name: "no row", answer: null },
  ])("clears a rating when the server answers with $name", async ({ answer }) => {
    const { ratingCalls } = mockApi(
      { 1: () => detail(1, { is_watched: false, rating: 6, review: "", updated_at: T0 }) },
      () => response({ user_data: answer }),
    );
    render(page(1));
    expect(await editor()).toHaveTextContent("Your rating: 6 / 10");
    expect(screen.queryByText("✓ Watched")).not.toBeInTheDocument();

    await userEvent.click(clear());

    expect(await screen.findByText("Your rating: not rated (out of 10)")).toBeVisible();
    expect(ratingCalls()[0][1]?.body).toBe(JSON.stringify({ rating: null }));
    expect(clear()).toHaveAttribute("aria-disabled", "true");
    await userEvent.click(clear());
    expect(ratingCalls()).toHaveLength(1);
  });

  it("offers the editor for a watched title without a rating", async () => {
    mockApi({ 1: () => detail(1, { is_watched: true, rating: null, review: "", updated_at: T0 }) });
    render(page(1));
    expect(await editor()).toHaveTextContent("not rated");
    expect(screen.getByText("✓ Watched")).toBeVisible();
  });

  it.each([
    { status: 500, message: "Could not save your rating. Try again." },
    { status: 404, message: "This title is not in your local library yet, so it cannot be rated." },
    { status: 409, message: "This title's identity could not be verified, so it cannot be rated." },
  ])("keeps the saved value and explains a $status", async ({ status, message }) => {
    mockApi(
      { 1: () => detail(1, { is_watched: false, rating: 6, review: "", updated_at: T0 }) },
      () => response({ error: "refused" }, status),
    );
    render(page(1));
    await editor();
    await userEvent.click(score(9));
    expect(await screen.findByRole("alert")).toHaveTextContent(message);
    expect(await editor()).toHaveTextContent("Your rating: 6 / 10");
    expect(score(6)).toHaveAttribute("aria-pressed", "true");
    expect(score(9)).toHaveAttribute("aria-disabled", "false");
  });

  it("blocks a second submit while saving", async () => {
    const answer = deferred();
    const { ratingCalls } = mockApi({ 1: () => detail(1, null) }, () => answer.promise);
    render(page(1));
    await editor();
    act(() => {
      score(4).click();
      score(5).click();
    });
    expect(score(5)).toHaveAttribute("aria-disabled", "true");
    expect(score(5).closest('[aria-busy="true"]')).not.toBeNull();
    // A busy region may hold back its announcements, so the status is outside it.
    expect(screen.getByText("Saving your rating…").closest("[aria-busy]")).toBeNull();
    fireEvent.click(score(6));
    expect(ratingCalls()).toHaveLength(1);

    await act(async () => answer.resolve(
      response({ user_data: { is_watched: false, rating: 4, review: "", updated_at: T1 } })));
    expect(await editor()).toHaveTextContent("Your rating: 4 / 10");
  });

  it("does not show a late answer on another title", async () => {
    const answer = deferred();
    const { ratingCalls } = mockApi({
      1: () => detail(1, null),
      2: () => detail(2, { is_watched: false, rating: 3, review: "", updated_at: T0 }),
    }, () => answer.promise);
    const view = render(page(1));
    await editor();
    await userEvent.click(score(10));
    expect(ratingCalls()).toHaveLength(1);

    view.rerender(page(2));
    expect(await screen.findByText("Your rating: 3 / 10")).toBeVisible();
    expect(score(5)).toHaveAttribute("aria-disabled", "false");
    // The shared setup also calls these between tests.
    vi.mocked(invalidateCatalogCache).mockClear();
    vi.mocked(invalidateWatchlistCache).mockClear();
    await settle(answer,
      response({ user_data: { is_watched: true, rating: 10, review: "", updated_at: T1 } }));

    expect(await editor()).toHaveTextContent("Your rating: 3 / 10");
    expect(screen.queryByText("✓ Watched")).not.toBeInTheDocument();
    expect(screen.queryByText("Your rating was saved.")).not.toBeInTheDocument();
    // The save still happened, so the lists must reload even without its editor.
    expect(invalidateCatalogCache).toHaveBeenCalledTimes(1);
    expect(invalidateWatchlistCache).toHaveBeenCalledTimes(1);
  });

  it("ignores a late reload of another title", async () => {
    const reload = deferred();
    let loads = 0;
    const { ratingCalls } = mockApi({
      1: () => (++loads === 1 ? detail(1, null) : reload.promise),
      2: () => detail(2, { is_watched: false, rating: 3, review: "", updated_at: T0 }),
    }, () => response({ user_data: { is_watched: false, rating: 5, review: "", updated_at: T1 } }));
    const view = render(page(1));
    await editor();
    await userEvent.click(screen.getByRole("button", { name: /add to watchlist/i }));
    await waitFor(() => expect(loads).toBe(2));

    view.rerender(page(2));
    expect(await screen.findByText("Your rating: 3 / 10")).toBeVisible();
    await settle(reload, detail(1, { is_watched: false, rating: 10, review: "", updated_at: T2 }));

    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("Title 2");
    expect(score(3)).toHaveAttribute("aria-pressed", "true");
    await userEvent.click(score(5));
    expect(await screen.findByText("Your rating: 5 / 10")).toBeVisible();
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("Title 2");
    expect(ratingCalls().map(([url]) => url)).toEqual([`/api/rating/2/?content_type=${kind}`]);
  });

  it.each([
    { action: "watched", before: false, button: /mark as watched/i },
    { action: "unwatched", before: true, button: /click to unmark/i },
  ])("does not show a late $action answer on another title", async ({ action, before, button }) => {
    const answer = deferred();
    mockApi(
      {
        1: () => detail(1, { is_watched: before, rating: 10, review: "Review 1", updated_at: T0 }),
        2: () => detail(2, { is_watched: before, rating: 3, review: "Review 2", updated_at: T0 }),
      },
      undefined,
      (pathname) => pathname === `/api/${action}/1/` ? answer.promise : response({ offers: [] }),
    );
    const view = render(page(1));
    await editor();
    await userEvent.click(screen.getByRole("button", { name: button }));

    view.rerender(page(2));
    expect(await screen.findByText("Your rating: 3 / 10")).toBeVisible();
    await settle(answer, response({
      user_data: { is_watched: !before, rating: 10, review: "Review 1", updated_at: T1 },
    }));

    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("Title 2");
    expect(await editor()).toHaveTextContent("Your rating: 3 / 10");
    expect(screen.getByText(/Review 2/)).toBeVisible();
    expect(screen.getByRole("button", { name: button })).toBeVisible();
  });

  it.each([
    { path: "/api/watched/1/", button: /mark as watched/i, message: /could not mark as watched/i },
    { path: "/api/movie/1/refresh/", button: /refresh availability/i, message: /refused/i },
  ])("does not show a late failure of $path on another title", async ({ path, button, message }) => {
    const answer = deferred();
    const { fetchMock } = mockApi(
      { 1: () => detail(1, null), 2: () => detail(2, null) },
      undefined,
      (pathname) => pathname === path ? answer.promise : response({ offers: [] }),
    );
    const view = render(page(1));
    await editor();
    await userEvent.click(screen.getByRole("button", { name: button }));
    expect(fetchMock.mock.calls.some(([url]) => url.startsWith(path))).toBe(true);
    view.rerender(page(2));
    expect(await screen.findByRole("heading", { name: /Title 2/ })).toBeVisible();
    expect(screen.getByRole("button", { name: button })).toBeEnabled();
    await settle(answer, response({ error: "refused" }, 500));
    expect(screen.queryByText(message)).not.toBeInTheDocument();
  });

  it("does not apply a late watchlist answer to another title", async () => {
    const answer = deferred();
    mockApi(
      { 1: () => detail(1, null), 2: () => detail(2, null) },
      undefined,
      (pathname) => pathname === "/api/watchlist/add/" ? answer.promise : response({ offers: [] }),
    );
    const view = render(page(1));
    await editor();
    await userEvent.click(screen.getByRole("button", { name: /add to watchlist/i }));
    view.rerender(page(2));
    expect(await screen.findByRole("heading", { name: /Title 2/ })).toBeVisible();
    await settle(answer, response({}));
    expect(screen.getByRole("button", { name: /add to watchlist/i })).toBeVisible();
  });

  it.each([
    { name: "a later date", secondDate: T2 },
    { name: "the same date", secondDate: T1 },
  ])("keeps the last save when the first answer arrives last, with $name", async ({ secondDate }) => {
    const first = deferred();
    const second = deferred();
    const { ratingCalls } = mockApi(
      { 1: () => detail(1, null), 2: () => detail(2, null) },
      () => (ratingCalls().length === 1 ? first.promise : second.promise),
    );
    const view = render(page(1));
    await editor();
    await userEvent.click(score(4));
    view.rerender(page(2));
    expect(await screen.findByRole("heading", { name: /Title 2/ })).toBeVisible();
    view.rerender(page(1));
    expect(await screen.findByRole("heading", { name: /Title 1/ })).toBeVisible();
    await userEvent.click(score(9));
    expect(ratingCalls()).toHaveLength(2);

    await settle(second,
      response({ user_data: { is_watched: false, rating: 9, review: "", updated_at: secondDate } }));
    expect(await editor()).toHaveTextContent("Your rating: 9 / 10");
    await settle(first,
      response({ user_data: { is_watched: false, rating: 4, review: "", updated_at: T1 } }));
    expect(await editor()).toHaveTextContent("Your rating: 9 / 10");
    expect(score(9)).toHaveAttribute("aria-pressed", "true");
  });

  it("ignores the first answer even if the latest save failed", async () => {
    const first = deferred();
    const { ratingCalls } = mockApi(
      { 1: () => detail(1, null), 2: () => detail(2, null) },
      () => (ratingCalls().length === 1 ? first.promise : response({ error: "refused" }, 500)),
    );
    const view = render(page(1));
    await editor();
    await userEvent.click(score(4));
    view.rerender(page(2));
    expect(await screen.findByRole("heading", { name: /Title 2/ })).toBeVisible();
    view.rerender(page(1));
    expect(await screen.findByRole("heading", { name: /Title 1/ })).toBeVisible();
    await userEvent.click(score(9));
    expect(await screen.findByRole("alert")).toBeVisible();

    await settle(first,
      response({ user_data: { is_watched: false, rating: 4, review: "", updated_at: T1 } }));
    expect(await editor()).toHaveTextContent("Your rating: not rated");
    expect(screen.getByRole("alert")).toBeVisible();
  });

  it("keeps a newer watched state and review when older detail answers land", async () => {
    const reloads = [deferred(), deferred()];
    let loads = 0;
    const old = { is_watched: false, rating: 6, review: "Old review", updated_at: T0 };
    mockApi(
      { 1: () => (++loads === 1 ? detail(1, old) : reloads[loads - 2].promise) },
      undefined,
      (pathname) => pathname.startsWith("/api/watched/")
        ? response({ user_data: { is_watched: true, rating: 6, review: "New review", updated_at: T1 } })
        : response({ offers: [] }),
    );
    render(page(1));
    await editor();
    expect(screen.queryByText("✓ Watched")).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: /add to watchlist/i }));
    await waitFor(() => expect(loads).toBe(2));
    await userEvent.click(screen.getByRole("button", { name: /mark as watched/i }));
    await waitFor(() => expect(loads).toBe(3));
    expect(screen.getByText("✓ Watched")).toBeVisible();
    expect(screen.getByText(/New review/)).toBeVisible();

    for (const reload of reloads) {
      await settle(reload, detail(1, old));
      expect(screen.getByText("✓ Watched")).toBeVisible();
      expect(screen.getByText(/New review/)).toBeVisible();
    }
  });

  it("keeps a saved rating when an older detail answer lands, and accepts newer data", async () => {
    const reload = deferred();
    let loads = 0;
    mockApi(
      {
        1: () => {
          loads += 1;
          if (loads === 2) return reload.promise;
          return loads === 1
            ? detail(1, { is_watched: false, rating: 6, review: "", updated_at: T0 })
            : detail(1, { is_watched: true, rating: 7, review: "", updated_at: T3 });
        },
      },
      () => response({ user_data: { is_watched: false, rating: 9, review: "", updated_at: T1 } }),
      (pathname) => pathname.startsWith("/api/watched/")
        ? response({ user_data: { is_watched: true, rating: 9, review: "", updated_at: T2 } })
        : response({ offers: [] }),
    );
    render(page(1));
    await editor();
    // Adding to the watchlist starts the reload that will land late.
    await userEvent.click(screen.getByRole("button", { name: /add to watchlist/i }));
    await waitFor(() => expect(loads).toBe(2));
    await userEvent.click(score(9));
    expect(await screen.findByText("Your rating: 9 / 10")).toBeVisible();
    expect(screen.getByRole("button", { name: /remove from watchlist/i })).toBeVisible();

    await settle(reload, detail(1, { is_watched: false, rating: 6, review: "", updated_at: T0 }));
    // The late answer was applied: it carries no watchlist membership.
    expect(await screen.findByRole("button", { name: /add to watchlist/i })).toBeVisible();
    expect(await editor()).toHaveTextContent("Your rating: 9 / 10");

    await userEvent.click(screen.getByRole("button", { name: /mark as watched/i }));
    expect(await screen.findByText("✓ Watched")).toBeVisible();
    expect(await screen.findByText("Your rating: 7 / 10")).toBeVisible();
  });

  it("does not offer the editor for a search-only title", async () => {
    mockApi({ 1: () => detail(1, null, null) });
    render(page(1));
    expect(await screen.findByRole("heading", { name: /Title 1/ })).toBeVisible();
    expect(screen.queryByRole("group", { name: /personal rating/i })).not.toBeInTheDocument();
  });
});
