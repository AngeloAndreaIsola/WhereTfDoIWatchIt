import React from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, render, screen, within } from "@testing-library/react";
import { CatalogCoverage } from "@/components/CatalogCoverage";

vi.mock("next/link", () => ({
  default: ({ href, children, ...props }: { href: string; children: React.ReactNode; [key: string]: unknown }) =>
    React.createElement("a", { href, ...props }, children),
}));

let query = "providers=netflix&country=US";
vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn(), replace: vi.fn() }),
  usePathname: () => "/catalog",
  useSearchParams: () => new URLSearchParams(query),
}));

vi.mock("@/components/CurrentLocationProvider", () => ({
  useCurrentLocation: () => ({ currentCountry: "NL" }),
}));

function coverage(name = "Netflix") {
  return {
    provider: { slug: name.toLowerCase(), name },
    country: "US",
    generated_at: "2026-01-02T12:00:00Z",
    titles: {
      known: 21, confirmed_included_or_free: 6, confirmed_extra_payment: 5, source_reported: 4,
      last_seen_earlier: 3, uncertain: 2, not_available_now: 1,
    },
    service_wide: { catalogue_entries: 90, unmatched_entries: 80, entries_not_listed: 70 },
    reads: {
      state: "no_recorded_read", last_catalogue_read_at: null, last_title_check_at: null,
      latest_incomplete: false, sources: [],
    },
  };
}

const valueOf = (label: string) => screen.getByText(label).nextElementSibling?.textContent;

describe("CatalogCoverage", () => {
  const mockFetch = vi.fn();

  beforeEach(() => {
    mockFetch.mockReset();
    vi.stubGlobal("fetch", mockFetch);
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("asks for one service and one country without sending a request", () => {
    const message = "Choose one service to see how much we know about it in your country.";
    const { rerender } = render(<CatalogCoverage providers={[]} country="US" />);
    expect(screen.getByText(message)).toBeInTheDocument();
    rerender(<CatalogCoverage providers={["netflix", "tubi"]} country="US" />);
    expect(screen.getByText(message)).toBeInTheDocument();
    rerender(<CatalogCoverage providers={["netflix"]} country="" />);
    expect(screen.getByText(message)).toBeInTheDocument();
    expect(mockFetch).not.toHaveBeenCalled();
  });

  it("shows the warning when no read is recorded", async () => {
    mockFetch.mockResolvedValue(Response.json(coverage()));
    render(<CatalogCoverage providers={["netflix"]} country="US" />);
    expect(
      await screen.findByText("No recorded catalogue read for this country. Titles may be missing.")
    ).toBeInTheDocument();
    expect(valueOf("Titles known")).toBe("21");
  });

  it("keeps extra payment apart from included titles", async () => {
    mockFetch.mockResolvedValue(Response.json(coverage()));
    render(<CatalogCoverage providers={["netflix"]} country="US" />);
    await screen.findByText("Titles known");
    expect(valueOf("Confirmed, included or free")).toBe("6");
    expect(valueOf("Confirmed, extra payment only")).toBe("5");
  });

  it("labels unmatched entries as covering all countries", async () => {
    mockFetch.mockResolvedValue(Response.json(coverage()));
    render(<CatalogCoverage providers={["netflix"]} country="US" />);
    const heading = await screen.findByText("For this service in all countries");
    const counts = within(heading.nextElementSibling as HTMLElement);
    expect(counts.getByText("Entries not matched to a title yet").nextElementSibling).toHaveTextContent("80");
    expect(counts.getByText("Stored entries that this page cannot show yet")).toBeInTheDocument();
  });

  it("uses the current location when no country is filtered", async () => {
    query = "providers=netflix";
    try {
      mockFetch.mockImplementation(() => Promise.resolve(Response.json({ results: [] })));
      const CatalogPage = (await import("@/app/catalog/page")).default;
      render(<CatalogPage />);
      await vi.waitFor(() => expect(mockFetch.mock.calls.map(([url]) => String(url))).toContain(
        "/api/catalog/coverage/?provider=netflix&country=NL"
      ));
    } finally {
      query = "providers=netflix&country=US";
    }
  });

  it("shows an error without hiding the results", async () => {
    mockFetch.mockImplementation((url: string) => {
      if (url.includes("/api/catalog/coverage/")) {
        return Promise.resolve(Response.json({ error: "broken" }, { status: 500 }));
      }
      if (url.includes("/api/catalog/unified/")) {
        return Promise.resolve(Response.json({
          count: 1, page: 1, total_pages: 1,
          results: [{
            id: "official_1", tmdb_id: 1, source: "official", source_indicator: "Official",
            title: "Still Listed", year: 2021, poster_path: "/p.jpg", content_type: "movie",
            provider: null, watchability: null, watch_url: null,
          }],
        }));
      }
      return Promise.resolve(Response.json({ results: [] }));
    });
    const CatalogPage = (await import("@/app/catalog/page")).default;
    render(<CatalogPage />);
    expect(await screen.findByText("Coverage could not be loaded.")).toBeInTheDocument();
    expect((await screen.findAllByText("Still Listed")).length).toBeGreaterThan(0);
    expect(mockFetch.mock.calls.map(([url]) => String(url))).toContain(
      "/api/catalog/coverage/?provider=netflix&country=US"
    );
  });

  it("ignores an old answer after the filters change", async () => {
    const answers: Record<string, (response: Response) => void> = {};
    mockFetch.mockImplementation((url: string) => new Promise<Response>((resolve) => {
      answers[url.includes("netflix") ? "netflix" : "tubi"] = resolve;
    }));
    const { rerender } = render(<CatalogCoverage providers={["netflix"]} country="US" />);
    rerender(<CatalogCoverage providers={["tubi"]} country="US" />);
    expect(mockFetch.mock.calls[0][1].signal.aborted).toBe(true);
    await act(async () => answers.tubi(Response.json(coverage("Tubi"))));
    expect(await screen.findByText("What we know about Tubi (US)")).toBeInTheDocument();
    await act(async () => answers.netflix(Response.json(coverage("Netflix"))));
    expect(screen.getByText("What we know about Tubi (US)")).toBeInTheDocument();
    expect(screen.queryByText(/Netflix/)).not.toBeInTheDocument();
  });
});
