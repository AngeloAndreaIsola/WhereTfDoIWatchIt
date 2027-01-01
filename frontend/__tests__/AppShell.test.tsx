import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { AppShell } from "@/components/AppShell";

vi.mock("@/components/AppNav", () => ({ AppNav: () => null }));

describe("AppShell", () => {
  it("credits every data source with a link on each page", () => {
    render(<AppShell>content</AppShell>);
    const footer = screen.getByRole("contentinfo");
    for (const [name, host] of [
      [/Movie of the Night/, "www.movieofthenight.com"],
      ["Watchmode", "www.watchmode.com"],
      ["JustWatch", "www.justwatch.com"],
      ["TMDB", "www.themoviedb.org"],
    ] as const) {
      const link = screen.getByRole("link", { name });
      expect(footer.contains(link)).toBe(true);
      expect(new URL((link as HTMLAnchorElement).href).host).toBe(host);
    }
  });
});
