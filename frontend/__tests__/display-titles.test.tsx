import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import MovieDetailPage from "@/app/movie/[tmdb_id]/page";
import PreferencesPage from "@/app/preferences/page";
import SeriesDetailPage from "@/app/tv/[tmdb_id]/page";
import { getCatalogCacheEpoch, getWatchlistCacheEpoch } from "@/lib/navigationCache";
import { getPreferenceSnapshot, resetPreferenceEvents } from "@/lib/preferenceEvents";
import { preferenceResponse } from "./helpers/preferenceResponse";

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn() }),
  useSearchParams: () => new URLSearchParams(),
}));

beforeEach(() => resetPreferenceEvents());
afterEach(() => vi.unstubAllGlobals());

function response(body: unknown, status = 200) {
  return { ok: status < 400, status, json: async () => body };
}

describe("Titles setting", () => {
  function mockPreferences(row: unknown = {}, putStatus = 200) {
    const puts: unknown[] = [];
    vi.stubGlobal("fetch", vi.fn(async (_url: string, init?: RequestInit) => {
      if (init?.method !== "PUT") return response(preferenceResponse(row));
      const body = JSON.parse(String(init.body));
      puts.push(body);
      return response(putStatus === 200 ? preferenceResponse(body) : {}, putStatus);
    }));
    return puts;
  }
  const group = () => screen.getByRole("group", { name: "Titles" });
  const radio = (name: RegExp) => within(group()).getByRole("radio", { name });
  const language = () => screen.queryByRole("combobox", { name: "Local language" });
  const save = () => fireEvent.click(screen.getByRole("button", { name: "Save Title Preferences" }));
  const ready = () => waitFor(() => expect(group()).toBeEnabled());

  it("starts on English and asks for a language only for local titles", async () => {
    mockPreferences();
    render(<PreferencesPage />);
    await ready();
    expect(radio(/^English/)).toBeChecked();
    expect(language()).not.toBeInTheDocument();

    fireEvent.click(radio(/^Local/));

    const options = within(language()!).getAllByRole("option").map((option) => option.textContent);
    expect(options).toEqual(expect.arrayContaining(["English", "Dutch", "Italian", "Japanese"]));
  });

  it("shows the saved choice, also for a language that is not in the list", async () => {
    mockPreferences({ title_mode: "local", title_locale: "pt-BR" });
    render(<PreferencesPage />);
    await ready();
    expect(radio(/^Local/)).toBeChecked();
    expect(language()).toHaveValue("pt-BR");
  });

  it("saves both fields and drops cached lists once acknowledged", async () => {
    const puts = mockPreferences();
    render(<PreferencesPage />);
    await ready();
    const epochs = [getCatalogCacheEpoch(), getWatchlistCacheEpoch()];
    fireEvent.click(radio(/^Local/));
    fireEvent.change(language()!, { target: { value: "it-IT" } });
    save();

    expect(await screen.findByText("Title preferences saved.")).toBeVisible();
    expect(puts).toEqual([{ title_mode: "local", title_locale: "it-IT" }]);
    expect([getCatalogCacheEpoch(), getWatchlistCacheEpoch()]).toEqual(epochs.map((epoch) => epoch + 1));
    expect(getPreferenceSnapshot().revision).toBe(1);
    expect(radio(/^Local/)).toBeChecked();
    expect(language()).toHaveValue("it-IT");
  });

  it("reports a refused save, keeps the choice and leaves cached lists alone", async () => {
    mockPreferences({}, 400);
    render(<PreferencesPage />);
    await ready();
    const epoch = getCatalogCacheEpoch();
    fireEvent.click(radio(/^Original/));
    save();

    expect(await screen.findByRole("alert")).toHaveTextContent("Failed to save title preferences (400)");
    expect(radio(/^Original/)).toBeChecked();
    expect(getCatalogCacheEpoch()).toBe(epoch);
  });

  it("cannot be saved when the current choice could not be loaded", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => response({}, 500)));
    render(<PreferencesPage />);
    expect(await screen.findByText("Failed to load preferences (500)")).toBeVisible();
    expect(group()).toBeDisabled();
    expect(screen.getByRole("button", { name: "Save Title Preferences" })).toBeDisabled();
  });
});

describe("detail pages", () => {
  function mockDetail(kind: "movie" | "series", fields: object) {
    const title = {
      id: 7, tmdb_id: 129, year: 2001, content_type: kind, title: "La città incantata",
      stored_title: "Spirited Away", original_title: "千と千尋の神隠し", ...fields,
    };
    const fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
      const { pathname } = new URL(url, "http://localhost");
      if (init?.method === "PATCH") return response({});
      if (pathname.startsWith(`/api/prime/${kind}/129/`)) {
        return response({ [kind]: title, offers: [], availability: { state: "unknown" } });
      }
      return response({ results: [], offers: [] });
    });
    vi.stubGlobal("fetch", fetchMock);
    return fetchMock;
  }

  it.each([
    { kind: "movie", Page: MovieDetailPage },
    { kind: "series", Page: SeriesDetailPage },
  ] as const)("shows the original title of a $kind only when it differs", async ({ kind, Page }) => {
    mockDetail(kind, {});
    const page = render(<Page params={{ tmdb_id: "129" }} />);
    expect(await screen.findByText("Original title: 千と千尋の神隠し")).toBeVisible();
    page.unmount();

    for (const original_title of ["La città incantata", "", undefined]) {
      mockDetail(kind, { original_title });
      const same = render(<Page params={{ tmdb_id: "129" }} />);
      expect(await screen.findByRole("heading", { level: 1 })).toHaveTextContent("La città incantata");
      expect(screen.queryByText(/Original title/)).not.toBeInTheDocument();
      same.unmount();
    }
  });

  it("edits the stored title and keeps the shown one when it did not change", async () => {
    const fetchMock = mockDetail("movie", {});
    render(<MovieDetailPage params={{ tmdb_id: "129" }} />);
    const heading = await screen.findByRole("heading", { level: 1 });
    const edit = () => fireEvent.click(screen.getByRole("button", { name: "Edit title & poster" }));
    const saveEdit = () => act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "Save manually" }));
    });

    edit();
    expect(screen.getByDisplayValue("Spirited Away")).toBeVisible();
    await saveEdit();
    const patch = fetchMock.mock.calls.find(([, init]) => init?.method === "PATCH");
    expect(JSON.parse(String(patch![1]!.body)).title).toBe("Spirited Away");
    expect(heading).toHaveTextContent("La città incantata");

    edit();
    fireEvent.change(screen.getByDisplayValue("Spirited Away"), { target: { value: "My title" } });
    await saveEdit();
    expect(heading).toHaveTextContent("My title");
    edit();
    expect(screen.getByDisplayValue("My title")).toBeVisible();
  });
});
