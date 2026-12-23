import { act, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import HomePage from "@/app/page";
import { useViewerPreferences, ViewerPreferencesProvider } from "@/components/ViewerPreferencesProvider";
import {
  enqueuePreferenceSave,
  getPreferenceSnapshot,
  resetPreferenceEvents,
} from "@/lib/preferenceEvents";
import { preferenceResponse } from "./helpers/preferenceResponse";

vi.mock("@/components/CurrentLocationProvider", () => ({
  useCurrentLocation: () => ({
    currentCountry: "IT",
    loading: false,
    error: null,
    setCurrentCountry: async () => {},
  }),
}));
vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn() }),
  useSearchParams: () => new URLSearchParams(),
}));

beforeEach(() => {
  resetPreferenceEvents();
  vi.useFakeTimers();
});
afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

const tick = (ms = 0) => act(async () => { await vi.advanceTimersByTimeAsync(ms); });

function deferred() {
  let resolve!: (value: ReturnType<typeof response>) => void;
  const promise = new Promise<ReturnType<typeof response>>((done) => { resolve = done; });
  return { promise, resolve };
}

function response(body: unknown, status = 200) {
  return { ok: status < 400, status, json: async () => body };
}

const rule = (language: string) => ({
  type: "viewers" as const,
  viewers: [{ name: "Viewer", languages: [language] }],
});

/** GETs answer at once with the saved rule; each PUT waits to be resolved. */
function mockPreferences(load: () => unknown = () => response({ language_rule: rule("EN") })) {
  const puts: Array<ReturnType<typeof deferred> & { language: string }> = [];
  let gets = 0;
  vi.stubGlobal("fetch", vi.fn((_url: string, init?: RequestInit) => {
    if (init?.method !== "PUT") {
      gets += 1;
      return Promise.resolve(load());
    }
    const body = JSON.parse(String(init.body));
    const held = deferred();
    const put = {
      ...held,
      // A bare success stands for the serializer's answer to this write.
      resolve: (value: ReturnType<typeof response>) =>
        held.resolve(value.status === 200 ? response(preferenceResponse(body)) : value),
      language: body.audio_languages[0],
    };
    puts.push(put);
    return put.promise;
  }));
  return { puts, gets: () => gets };
}

function Editor() {
  const { viewersRule, setViewersRule, error } = useViewerPreferences();
  return (
    <div>
      <output>{viewersRule.viewers[0].languages.join(",")}</output>
      {error && <p role="alert">{error}</p>}
      {["IT", "FR", "DE"].map((language) => (
        <button key={language} onClick={() => setViewersRule(rule(language))}>{language}</button>
      ))}
    </div>
  );
}

const renderEditor = () => render(<ViewerPreferencesProvider><Editor /></ViewerPreferencesProvider>);
const choose = (language: string) => fireEvent.click(screen.getByRole("button", { name: language }));
const shown = () => screen.getByRole("status").textContent;

describe("viewer language saves", () => {
  it("sends one save at a time and finishes on the last intent", async () => {
    const api = mockPreferences();
    renderEditor();
    await tick();

    choose("IT");
    await tick(499);
    expect(api.puts).toHaveLength(0);
    await tick(1);
    choose("FR");
    await tick(500);
    choose("IT");
    await tick(500);
    expect(api.puts.map((put) => put.language)).toEqual(["IT"]);
    expect(getPreferenceSnapshot()).toEqual({ revision: 0, pending: true, failed: false });

    api.puts[0].resolve(response({}));
    await tick();
    expect(api.puts.map((put) => put.language)).toEqual(["IT", "IT"]);
    api.puts[1].resolve(response({}));
    await tick();
    expect(getPreferenceSnapshot()).toEqual({ revision: 2, pending: false, failed: false });
    expect(shown()).toBe("IT");
  });

  it("reports a failed save without committing it", async () => {
    const api = mockPreferences();
    renderEditor();
    await tick();
    choose("IT");
    await tick(500);
    api.puts[0].resolve(response({}, 400));
    await tick();

    expect(screen.getByRole("alert")).toHaveTextContent("Failed to save preferences (400)");
    expect(getPreferenceSnapshot()).toEqual({ revision: 0, pending: false, failed: true });
  });

  it("ignores an old failure once a newer edit exists", async () => {
    const api = mockPreferences();
    renderEditor();
    await tick();
    choose("IT");
    await tick(500);
    choose("FR");
    api.puts[0].resolve(response({}, 400));
    await tick();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();

    await tick(500);
    api.puts[1].resolve(response({}));
    await tick();
    expect(getPreferenceSnapshot()).toEqual({ revision: 1, pending: false, failed: false });
  });

  it("keeps order and reads after the old save across a remount", async () => {
    const api = mockPreferences();
    const first = renderEditor();
    await tick();
    choose("IT");
    await tick(500);
    first.unmount();

    renderEditor();
    await tick();
    expect(api.gets()).toBe(1);
    choose("FR");
    await tick(500);
    expect(api.puts).toHaveLength(1);

    api.puts[0].resolve(response({}));
    await tick(); // the read completes and loading ends
    await tick(500);
    expect(api.gets()).toBe(2);
    expect(api.puts.map((put) => put.language)).toEqual(["IT", "FR"]);
    expect(shown()).toBe("FR");
    api.puts[1].resolve(response({}));
    await tick();
  });

  it("saves an edit that is still debouncing at unmount", async () => {
    const api = mockPreferences();
    const view = renderEditor();
    await tick();
    choose("IT");
    view.unmount();
    await tick(500);

    expect(api.puts.map((put) => put.language)).toEqual(["IT"]);
    api.puts[0].resolve(response({}));
    await tick();
  });

  it("does not let a late initial read replace an edit", async () => {
    const load = deferred();
    const api = mockPreferences(() => load.promise);
    renderEditor();
    choose("IT");
    load.resolve(response({ language_rule: rule("EN") }));
    await tick();
    await tick(500);

    expect(shown()).toBe("IT");
    expect(api.puts.map((put) => put.language)).toEqual(["IT"]);
    api.puts[0].resolve(response({}));
    await tick();
  });

  it("does not save defaults after a failed load", async () => {
    const api = mockPreferences(() => response({}, 500));
    renderEditor();
    await tick(1000);

    expect(api.puts).toHaveLength(0);
    expect(screen.getByRole("alert")).toHaveTextContent("Failed to load preferences (500)");
  });
});

describe("homepage after committed preference changes", () => {
  function mockHomepage() {
    const requests: Array<ReturnType<typeof deferred> & { url: string; signal?: AbortSignal | null }> = [];
    vi.stubGlobal("fetch", vi.fn((url: string, init?: RequestInit) => {
      if (!url.startsWith("/api/homepage/")) return Promise.resolve(response({ results: [] }));
      const request = { ...deferred(), url, signal: init?.signal };
      requests.push(request);
      return request.promise;
    }));
    return requests;
  }

  const lane = (url: string, title: string) => {
    const contentType = new URL(url, "http://localhost").searchParams.get("content_type");
    return response({
      count: 1,
      results: [{
        id: 1,
        tmdb_id: 42,
        content_type: contentType,
        title: `${title} ${contentType}`,
        year: 2000,
        poster_path: "/poster.jpg",
        genres: [],
        tmdb_rating: null,
        watchability: { status: "watchable_here" },
      }],
    });
  };

  const save = () => {
    const put = deferred();
    act(() => { void enqueuePreferenceSave("test", () => put.promise); });
    return put;
  };

  it("keeps results while pending or failed, and refetches both lanes once on commit", async () => {
    const requests = mockHomepage();
    render(<HomePage />);
    requests.forEach((request) => request.resolve(lane(request.url, "Old")));
    await tick();

    const failing = save();
    expect(screen.getByText(/Saving preferences/)).toBeVisible();
    failing.resolve(response({}, 500));
    await tick();
    expect(screen.getByText(/could not be confirmed/)).toBeVisible();
    expect(screen.getByText("Old movie")).toBeInTheDocument();
    expect(requests).toHaveLength(2);

    const succeeding = save();
    await tick();
    succeeding.resolve(response({}));
    await tick();
    expect(screen.queryByText(/Old (movie|series)/)).not.toBeInTheDocument();
    expect(screen.queryByText(/preference change|Saving preferences/)).not.toBeInTheDocument();
    expect(requests).toHaveLength(4);
    expect(requests.slice(2).map((request) => request.url)).toEqual(
      requests.slice(0, 2).map((request) => request.url),
    );
  });

  it("discards late responses from superseded revisions", async () => {
    const requests = mockHomepage();
    render(<HomePage />);
    for (let i = 0; i < 2; i += 1) {
      const put = save();
      await tick();
      put.resolve(response({}));
      await tick();
    }
    expect(requests).toHaveLength(6);
    expect(requests.slice(0, 4).every((request) => request.signal?.aborted)).toBe(true);

    requests.slice(4).forEach((request) => request.resolve(lane(request.url, "Current")));
    await tick();
    requests.slice(0, 4).forEach((request) => request.resolve(lane(request.url, "Stale")));
    await tick();
    expect(screen.getByText("Current movie")).toBeInTheDocument();
    expect(screen.getByText("Current series")).toBeInTheDocument();
    expect(screen.queryByText(/Stale/)).not.toBeInTheDocument();
  });
});
