import { afterEach, describe, expect, it, vi } from "vitest";
import { fetchWatchableHomepage } from "@/lib/api";

afterEach(() => vi.unstubAllGlobals());

const MALFORMED = "Unexpected response while loading watchable titles";

function row(overrides: Record<string, unknown> = {}) {
  return {
    id: 1,
    tmdb_id: 42,
    content_type: "movie",
    title: "Title",
    year: 2000,
    poster_path: "/poster.jpg",
    genres: [{ id: 18, name: "Drama" }],
    tmdb_rating: 7.5,
    watchability: { status: "watchable_here" },
    ...overrides,
  };
}

function mockFetch(body: unknown, status = 200) {
  const fetchMock = vi.fn(async () => ({ ok: status < 400, status, json: async () => body }));
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

const load = (body: unknown) => {
  mockFetch(body);
  return fetchWatchableHomepage("movie", "IT", 24);
};

describe("fetchWatchableHomepage", () => {
  it("makes exactly one request with the typed, country-scoped arguments", async () => {
    const fetchMock = mockFetch({ results: [], count: 0 });
    const { signal } = new AbortController();

    await fetchWatchableHomepage("series", "IT", 48, signal);

    expect(fetchMock.mock.calls).toEqual([
      ["/api/homepage/?content_type=series&page_size=48&current_country=IT", { signal }],
    ]);
  });

  it.each([null, "text", 3, [], {}, { results: null }, { results: {} }])(
    "rejects a malformed top-level payload: %j",
    async (body) => {
      await expect(load(body)).rejects.toThrow(MALFORMED);
    },
  );

  it("rejects a successful response that is not JSON", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => ({
      ok: true,
      status: 200,
      json: async () => { throw new SyntaxError("Unexpected token"); },
    })));

    await expect(fetchWatchableHomepage("movie", "IT", 24)).rejects.toThrow(MALFORMED);
  });

  it.each([null, {}, { error: { detail: "x" } }])(
    "falls back to the status message for a malformed error body: %j",
    async (body) => {
      const fetchMock = mockFetch(body, 500);

      await expect(fetchWatchableHomepage("movie", "IT", 24)).rejects.toThrow(
        "Failed to load watchable titles (500)",
      );
      expect(fetchMock).toHaveBeenCalledTimes(1);
    },
  );

  it.each([
    null,
    "row",
    [],
    row({ id: undefined }),
    row({ id: "1" }),
    row({ tmdb_id: "42" }),
    row({ tmdb_id: 0 }),
    row({ tmdb_id: -1 }),
    row({ tmdb_id: 4.2 }),
    row({ title: null }),
    row({ title: "   " }),
    row({ content_type: "series" }),
    row({ content_type: "Movie" }),
    row({ content_type: undefined }),
    row({ watchability: null }),
    row({ watchability: {} }),
    row({ watchability: { status: "purchase_only" } }),
    row({ watchability: { status: "unknown" } }),
    row({ watchability: { status: "checking" } }),
    row({ watchability: { status: "available_elsewhere" } }),
    row({ watchability: { status: "WATCHABLE_HERE" } }),
  ])("drops an ineligible row and does not count it: %j", async (bad) => {
    const data = await load({ results: [row({ id: 2, tmdb_id: 7 }), bad], count: 90 });

    expect(data.results.map((item) => item.tmdb_id)).toEqual([7]);
    expect(data.count).toBe(1);
  });

  it("does not count a repeated title twice", async () => {
    const data = await load({ results: [row(), row()], count: 2 });

    expect(data.results).toHaveLength(1);
    expect(data.count).toBe(1);
  });

  it("keeps valid rows of both eligible statuses and their metadata", async () => {
    const rows = [row(), row({ id: 2, tmdb_id: 7, watchability: { status: "watchable_vpn" } })];

    await expect(load({ results: rows, count: 2 })).resolves.toEqual({ results: rows, count: 2 });
  });

  it("blanks invalid optional metadata without dropping the title", async () => {
    const data = await load({
      results: [row({
        year: "2000",
        poster_path: 5,
        genres: [null, "Drama", { id: "18", name: "Drama" }, { id: 35, name: "Comedy" }],
        tmdb_rating: "7.5",
      })],
      count: 1,
    });

    expect(data.results[0]).toMatchObject({
      year: null,
      poster_path: null,
      genres: [{ id: 35, name: "Comedy" }],
      tmdb_rating: null,
    });
    expect(data.count).toBe(1);
  });

  it("normalises absent optional metadata", async () => {
    const data = await load({
      results: [row({ year: undefined, poster_path: undefined, genres: undefined, tmdb_rating: undefined })],
      count: 1,
    });

    expect(data.results[0]).toMatchObject({ year: null, poster_path: null, genres: [], tmdb_rating: null });
  });

  it("preserves a server total larger than the returned page", async () => {
    await expect(load({ results: [row()], count: 137 })).resolves.toMatchObject({ count: 137 });
  });

  it.each([undefined, null, "5", -1, 0, 1.5, 2.5, NaN, Infinity])(
    "falls back to the accepted rows for an invalid count: %s",
    async (count) => {
      const data = await load({ results: [row(), row({ id: 2, tmdb_id: 7 })], count });

      expect(data.count).toBe(2);
    },
  );

  it("counts nothing when no rows are returned", async () => {
    await expect(load({ results: [], count: 5 })).resolves.toEqual({ results: [], count: 0 });
  });
});
