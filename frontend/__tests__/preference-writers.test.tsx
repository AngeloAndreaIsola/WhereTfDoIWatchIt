import { act, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import HomePage from "@/app/page";
import PreferencesPage from "@/app/preferences/page";
import { CurrentLocationProvider, useCurrentLocation } from "@/components/CurrentLocationProvider";
import { FilterBar, DEFAULT_FILTER_STATE } from "@/components/FilterBar";
import { useViewerPreferences, ViewerPreferencesProvider } from "@/components/ViewerPreferencesProvider";
import { getPreferenceSnapshot, resetPreferenceEvents } from "@/lib/preferenceEvents";
import { preferenceResponse } from "./helpers/preferenceResponse";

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

function response(body: unknown, status = 200) {
  return { ok: status < 400, status, json: async () => body };
}

function deferred() {
  let resolve!: (value: ReturnType<typeof response>) => void;
  const promise = new Promise<ReturnType<typeof response>>((done) => { resolve = done; });
  return { promise, resolve };
}

type Held = ReturnType<typeof deferred> & { url: string; body?: unknown };

/** PUTs and homepage lanes are always held; other reads answer unless `hold` says so. */
function mockApi(prefs: unknown = {}, hold: (url: string) => boolean = () => false) {
  const puts: Held[] = [];
  const reads: Held[] = [];
  const urls: string[] = [];
  vi.stubGlobal("fetch", vi.fn((url: string, init?: RequestInit) => {
    urls.push(url);
    if (init?.method === "PUT") {
      const put = { ...deferred(), url, body: JSON.parse(String(init.body)) };
      puts.push(put);
      return put.promise;
    }
    if (url.startsWith("/api/homepage/") || hold(url)) {
      const read = { ...deferred(), url };
      reads.push(read);
      return read.promise;
    }
    return Promise.resolve(response(url === "/api/preferences/" ? prefs : { results: [] }));
  }));
  return { puts, reads, urls, bodies: () => puts.map((put) => put.body) };
}

const settle = async (request: Held, body: unknown = {}, status = 200) => {
  // Only held PUTs have a request body; reads answer with `body` as it is.
  const saved = status === 200 && request.body !== undefined;
  request.resolve(response(saved ? preferenceResponse(request.body, body) : body, status));
  await tick();
};

const click = (name: string) => fireEvent.click(screen.getByRole("button", { name }));

describe("VPN toggle", () => {
  const renderBar = () => render(<FilterBar filters={DEFAULT_FILTER_STATE} onChange={vi.fn()} />);
  const box = () => screen.getByRole("checkbox", { name: "I can use a VPN" });

  it("serializes on/off/on and finishes on the last intent", async () => {
    const api = mockApi({ vpn_enabled: false });
    renderBar();
    await tick();

    for (const expected of [true, false, true]) {
      fireEvent.click(box());
      await tick();
      expect((box() as HTMLInputElement).checked).toBe(expected);
    }
    expect(api.bodies()).toEqual([{ vpn_enabled: true }]);
    expect(getPreferenceSnapshot().revision).toBe(0);

    await settle(api.puts[0]);
    expect(api.bodies()).toEqual([{ vpn_enabled: true }, { vpn_enabled: true }]);
    await settle(api.puts[1]);
    expect(box()).toBeChecked();
    expect(getPreferenceSnapshot()).toEqual({ revision: 2, pending: false, failed: false });
  });

  it("ignores a superseded failure and rolls back a current one", async () => {
    const api = mockApi({ vpn_enabled: false });
    renderBar();
    await tick();
    fireEvent.click(box());
    await tick();
    fireEvent.click(box());

    await settle(api.puts[0], {}, 400);
    expect(box()).not.toBeChecked();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    await settle(api.puts[1]);

    fireEvent.click(box());
    await tick();
    await settle(api.puts[2], {}, 400);
    expect(box()).not.toBeChecked();
    expect(screen.getByRole("alert")).toHaveTextContent("Failed to save VPN setting (400)");
    expect(getPreferenceSnapshot()).toEqual({ revision: 1, pending: false, failed: true });
  });

  it("does not let a late initial read replace a saved toggle", async () => {
    const api = mockApi({}, (url) => url === "/api/preferences/");
    renderBar();
    fireEvent.click(box());
    await tick();
    await settle(api.puts[0]);
    await settle(api.reads[0], { vpn_enabled: false });
    expect(box()).toBeChecked();
  });
});

function Location() {
  const { currentCountry, loading, error, setCurrentCountry } = useCurrentLocation();
  return (
    <div>
      <output data-testid="country">{loading ? "loading" : currentCountry}</output>
      {error && <p data-testid="location-error">{error}</p>}
      {["FR", "DE"].map((code) => (
        <button key={code} onClick={() => { setCurrentCountry(code).catch(() => {}); }}>{code}</button>
      ))}
    </div>
  );
}

const renderLocation = () => render(<CurrentLocationProvider><Location /></CurrentLocationProvider>);
const country = () => screen.getByTestId("country").textContent;

describe("current location", () => {
  it("does not detect over a choice made during the initial read", async () => {
    const api = mockApi({}, (url) => url === "/api/preferences/");
    renderLocation();
    click("FR");
    await tick();
    await settle(api.reads[0], {});
    await settle(api.puts[0]);

    expect(country()).toBe("FR");
    expect(api.urls).not.toContain("/api/geo/ip/");
    expect(api.bodies()).toEqual([{ current_country: "FR" }]);
  });

  it("does not save a detection that arrives after a choice", async () => {
    const api = mockApi({}, (url) => url === "/api/geo/ip/");
    renderLocation();
    await tick();
    click("FR");
    await tick();
    await settle(api.puts[0]);
    await settle(api.reads[0], { country: "IN" });

    expect(country()).toBe("FR");
    expect(api.bodies()).toEqual([{ current_country: "FR" }]);
  });

  it("queues a choice behind an in-flight detection save and never shows the detection", async () => {
    const api = mockApi({}, (url) => url === "/api/geo/ip/");
    renderLocation();
    await tick();
    await settle(api.reads[0], { country: "IN" });
    click("FR");
    await tick();
    expect(api.bodies()).toEqual([{ current_country: "IN" }]);

    await settle(api.puts[0]);
    expect(country()).toBe("loading");
    await settle(api.puts[1]);
    expect(country()).toBe("FR");
    expect(api.bodies()).toEqual([{ current_country: "IN" }, { current_country: "FR" }]);
  });

  it("waits for pending manual saves before reading again after a remount", async () => {
    const api = mockApi({}, (url) => url === "/api/preferences/" || url === "/api/geo/ip/");
    const first = renderLocation();
    await tick();
    await settle(api.reads[0], {});
    await settle(api.reads[1], {});
    click("FR");
    await tick();
    click("DE");
    first.unmount();
    renderLocation();
    await tick();

    // One save is in flight and one queued: a read now could only look empty.
    expect(api.reads).toHaveLength(2);
    await settle(api.puts[0]);
    expect(api.reads).toHaveLength(2);
    await settle(api.puts[1]);
    expect(api.reads).toHaveLength(3);
    await settle(api.reads[2], { current_country: "DE" });

    expect(country()).toBe("DE");
    expect(api.bodies()).toEqual([{ current_country: "FR" }, { current_country: "DE" }]);
  });

  it("does not detect over a pending country acknowledged before a stale empty remount read", async () => {
    const api = mockApi({}, (url) => url === "/api/preferences/" || url === "/api/geo/ip/");
    const first = renderLocation();
    await tick();
    await settle(api.reads[0], {});
    await settle(api.reads[1], {});
    click("FR");
    await tick();
    first.unmount();
    renderLocation();
    await tick();
    await settle(api.puts[0]);
    await settle(api.reads[2], {});
    expect(country()).toBe("FR");
    expect(api.reads).toHaveLength(3);
    expect(api.bodies()).toEqual([{ current_country: "FR" }]);
  });

  it("does not detect over a previously acknowledged country on an empty remount read", async () => {
    const api = mockApi({}, (url) => url === "/api/preferences/" || url === "/api/geo/ip/");
    const first = renderLocation();
    await tick();
    await settle(api.reads[0], {});
    await settle(api.reads[1], {});
    click("DE");
    await tick();
    await settle(api.puts[0]);
    first.unmount();
    renderLocation();
    await tick();
    await settle(api.reads[2], {});
    expect(country()).toBe("DE");
    expect(api.reads).toHaveLength(3);
    expect(api.bodies()).toEqual([{ current_country: "DE" }]);
  });

  it("does not detect from a read that answers after unmount", async () => {
    const api = mockApi({}, (url) => url === "/api/preferences/");
    const view = renderLocation();
    view.unmount();
    await settle(api.reads[0], {});

    expect(api.urls).not.toContain("/api/geo/ip/");
    expect(api.puts).toHaveLength(0);
  });

  it("does not save a detection that answers after unmount, but the next mount still detects", async () => {
    const api = mockApi({}, (url) => url === "/api/geo/ip/");
    const view = renderLocation();
    await tick();
    view.unmount();
    await settle(api.reads[0], { country: "IN" });
    expect(api.puts).toHaveLength(0);

    renderLocation();
    await tick();
    await settle(api.reads[1], { country: "IT" });
    await settle(api.puts[0]);
    expect(country()).toBe("IT");
    expect(api.bodies()).toEqual([{ current_country: "IT" }]);
  });

  it("keeps the acknowledged country when the newest save fails", async () => {
    const api = mockApi({ current_country: "IT" });
    renderLocation();
    await tick();
    click("FR");
    await tick();
    click("DE");
    await settle(api.puts[0]);
    expect(country()).toBe("IT");
    await settle(api.puts[1], {}, 400);

    // FR reached the server, so it is what results must reflect.
    expect(country()).toBe("FR");
    expect(screen.getByTestId("location-error")).toHaveTextContent("Failed to save current location (400)");
    expect(getPreferenceSnapshot()).toEqual({ revision: 1, pending: false, failed: true });
  });

  it("refetches each homepage lane once, for the new country, on acknowledgement", async () => {
    const api = mockApi({ current_country: "IT" });
    render(<CurrentLocationProvider><Location /><HomePage /></CurrentLocationProvider>);
    await tick();
    expect(api.reads).toHaveLength(2);

    click("FR");
    await tick();
    expect(screen.getByText(/Saving preferences/)).toBeVisible();
    expect(api.reads).toHaveLength(2);

    await settle(api.puts[0]);
    expect(api.reads.slice(2).map((read) => new URL(read.url, "http://localhost").searchParams.get("current_country")))
      .toEqual(["FR", "FR"]);
  });
});

describe("ranking save and reset", () => {
  const ranking = {
    version: 1,
    source_priority: ["unofficial", "local", "official"],
    prefer_official: false,
    prefer_local: true,
    prefer_entitled: true,
    provider_priority: ["netflix"],
  };
  const defaults = {
    ...ranking,
    source_priority: ["official", "local", "unofficial"],
    prefer_official: true,
    provider_priority: [],
  };
  const official = () => screen.getByRole("checkbox", { name: /Prefer official sources/ });

  it("serializes save then reset and applies only the reset result", async () => {
    const api = mockApi({ ranking_preferences: ranking });
    render(<PreferencesPage />);
    await tick();
    click("Save Ranking Preferences");
    await tick();
    click("Reset to defaults");
    await tick();
    expect(api.bodies()).toEqual([{ ranking_preferences: ranking }]);

    await settle(api.puts[0], { ranking_preferences: ranking });
    expect(screen.queryByText(/saved successfully/)).not.toBeInTheDocument();
    expect(api.bodies()[1]).toEqual({ ranking_preferences: { reset: true } });
    await settle(api.puts[1], { ranking_preferences: defaults });

    expect(official()).toBeChecked();
    expect(screen.getByText("Reset to default ranking preferences.")).toBeVisible();
  });

  it("keeps a newer unsaved change when an older save answers", async () => {
    const api = mockApi({ ranking_preferences: ranking });
    render(<PreferencesPage />);
    await tick();
    click("Save Ranking Preferences");
    await tick();
    fireEvent.click(official());
    await settle(api.puts[0], { ranking_preferences: ranking });

    expect(official()).toBeChecked();
    expect(screen.getByText(/Newer changes are not saved yet/)).toBeVisible();
  });

  it("reports a failed reset without claiming success", async () => {
    const api = mockApi({ ranking_preferences: ranking });
    render(<PreferencesPage />);
    await tick();
    click("Reset to defaults");
    await tick();
    await settle(api.puts[0], {}, 400);

    expect(screen.getByText("Failed to reset preferences (400)")).toBeVisible();
    expect(official()).not.toBeChecked();
    expect(getPreferenceSnapshot()).toEqual({ revision: 0, pending: false, failed: true });
  });
});

describe("viewer languages", () => {
  function Editor() {
    const { setViewersRule } = useViewerPreferences();
    return (
      <button onClick={() => setViewersRule({ type: "viewers", viewers: [{ name: "Viewer", languages: ["FR"] }] })}>
        FR
      </button>
    );
  }

  it("does not seed a missing rule, and is pending from the moment of an edit", async () => {
    const api = mockApi({ audio_languages: ["DE"], subtitle_languages: ["ES"] });
    render(<ViewerPreferencesProvider><Editor /></ViewerPreferencesProvider>);
    await tick(1000);
    expect(api.puts).toHaveLength(0);

    click("FR");
    expect(getPreferenceSnapshot().pending).toBe(true);
    expect(api.puts).toHaveLength(0);
    await tick(500);
    await settle(api.puts[0]);
    expect(getPreferenceSnapshot()).toEqual({ revision: 1, pending: false, failed: false });
  });
});
