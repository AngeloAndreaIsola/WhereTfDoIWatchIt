import React from "react";
import { afterEach, beforeEach, describe, it, expect, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { FilterBar, FilterState } from "@/components/FilterBar";

vi.mock("next/link", () => ({
  default: ({
    href,
    children,
    ...props
  }: {
    href: string;
    children: React.ReactNode;
    [key: string]: unknown;
  }) => React.createElement("a", { href, ...props }, children),
}));

const BASE: FilterState = {
  q: "",
  content_type: "all",
  genre: "",
  year_min: "",
  year_max: "",
  actors: [],
  providers: [],
  country: "",
  status: "",
  quality: "",
  score_min: "",
  sort_by: "",
  watched: "all",
  access: "",
  duration_min: "",
  duration_max: "",
  audio_languages: "",
  subtitle_languages: "",
  provider_categories: [],
};

/**
 * Owner-selected C93 option 1: stage edits until Apply; Reset filters clears
 * active results and draft, but draft-only clearing must not emit onChange.
 * Test-only compatibility selector separates behavior from the new label.
 */
const resetButton = () => screen.getByRole("button", { name: /^Reset(?: filters)?$/i });

const mockFetch = vi.fn();
beforeEach(() => {
  mockFetch.mockReset().mockImplementation(async (input: string) => {
    if (input === "/api/genres/") return { ok: true, json: async () => ({ results: [{ id: 28, name: "Action" }] }) };
    if (input === "/api/providers/") return { ok: true, json: async () => [] };
    if (input === "/api/preferences/") return { ok: true, json: async () => ({ vpn_enabled: true, current_country: "US" }) };
    return { ok: false, status: 404, json: async () => ({}) };
  });
  vi.stubGlobal("fetch", mockFetch);
});
afterEach(() => vi.unstubAllGlobals());

const preferenceWriteCount = () => mockFetch.mock.calls.filter(([url, options]) =>
  String(url).includes("/api/preferences/") && Boolean(options?.method) &&
  !["GET", "HEAD"].includes(String(options.method).toUpperCase())
).length;
function setup(initial: Partial<FilterState> = {}) {
  const onChange = vi.fn();
  const utils = render(
    React.createElement(FilterBar, {
      filters: { ...BASE, ...initial },
      onChange,
      showStatusFilter: true,
    })
  );
  const apply = () => screen.getByRole("button", { name: "Apply filters" });
  const reset = resetButton;
  return { onChange, apply, reset, ...utils };
}

describe("FilterBar apply/reset staging", () => {
  it("renders an Apply filters button", () => {
    setup();
    expect(screen.getByRole("button", { name: "Apply filters" })).toBeInTheDocument();
  });

  it("disables Apply and Reset until something actually changes", () => {
    const { apply, reset } = setup();

    expect(apply()).toBeDisabled();
    expect(reset()).toBeDisabled();
  });

  it("does not emit onChange when a control changes", async () => {
    const user = userEvent.setup();
    const { onChange } = setup();

    await user.type(screen.getByPlaceholderText("Search by title..."), "matrix");
    await user.click(screen.getByRole("button", { name: "Movies" }));
    await user.selectOptions(screen.getByLabelText("Watched status"), "watched");
    await user.type(screen.getByPlaceholderText("e.g. 2020"), "2019");

    expect(onChange).not.toHaveBeenCalled();
  });

  it("emits once on Apply, carrying every staged change", async () => {
    const user = userEvent.setup();
    const { onChange, apply } = setup();

    await user.type(screen.getByPlaceholderText("Search by title..."), "matrix");
    await user.click(screen.getByRole("button", { name: "Movies" }));
    await user.selectOptions(screen.getByLabelText("Watched status"), "unwatched");

    await user.click(apply());

    expect(onChange).toHaveBeenCalledTimes(1);
    expect(onChange).toHaveBeenCalledWith(
      expect.objectContaining({
        q: "matrix",
        content_type: "movie",
        watched: "unwatched",
      })
    );
  });

  it("keeps Apply disabled until Apply has been pressed", async () => {
    const user = userEvent.setup();
    const { apply } = setup();

    await user.selectOptions(screen.getByLabelText("Watched status"), "watched");
    expect(apply()).toBeEnabled();
    expect(
      screen.getByText("Unapplied filter changes")
    ).toBeInTheDocument();

    await user.click(apply());
    expect(apply()).toBeDisabled();
    expect(screen.queryByText("Unapplied filter changes")).toBeNull();
  });

  it("shows the staged value in the control while results are unchanged", async () => {
    const user = userEvent.setup();
    setup();

    const select = screen.getByLabelText("Watched status") as HTMLSelectElement;
    expect(select.value).toBe("all");

    await user.selectOptions(select, "watched");
    // The control moved; the applied value has not.
    expect(select.value).toBe("watched");
  });

  it("uses the exact Reset filters label", () => {
    setup();
    expect(screen.getAllByRole("button", { name: "Reset filters" })).toHaveLength(1);
  });

  it("has one shared reset action rather than a redundant Clear all filters control", () => {
    setup({ q: "active" });
    expect(screen.getAllByRole("button", { name: /^Reset(?: filters)?$/i })).toHaveLength(1);
    expect(screen.queryByRole("button", { name: "Clear all filters" })).not.toBeInTheDocument();
  });

  it("keeps Reset enabled after Apply and clears applied filters exactly once", async () => {
    const user = userEvent.setup();
    const { onChange, apply, reset } = setup();
    await user.selectOptions(screen.getByLabelText("Watched status"), "watched");
    await user.click(apply());
    expect(onChange).toHaveBeenCalledTimes(1);
    expect(onChange).toHaveBeenLastCalledWith({ ...BASE, watched: "watched" });
    expect(apply()).toBeDisabled();

    expect(reset()).toBeEnabled();
    await user.click(reset());
    expect(onChange).toHaveBeenCalledTimes(2);
    expect(onChange).toHaveBeenLastCalledWith(BASE);
    expect(screen.getByLabelText("Watched status")).toHaveValue("all");
    expect(apply()).toBeDisabled();
    expect(reset()).toBeDisabled();
  });

  it("keeps Reset enabled when an applied active filter is staged back to defaults", async () => {
    const user = userEvent.setup();
    const { onChange, apply, reset } = setup({ watched: "watched" });
    await user.selectOptions(screen.getByLabelText("Watched status"), "all");
    expect(apply()).toBeEnabled();
    expect(reset()).toBeEnabled();
    expect(onChange).not.toHaveBeenCalled();
    await user.click(reset());
    expect(onChange).toHaveBeenCalledTimes(1);
    expect(onChange).toHaveBeenCalledWith(BASE);
    expect(apply()).toBeDisabled();
    expect(reset()).toBeDisabled();
  });

  it("clears every applied and staged FilterState dimension with one callback", async () => {
    const user = userEvent.setup();
    const active: FilterState = {
      q: "active title", content_type: "series", genre: "28",
      year_min: "1990", year_max: "2020", actors: [{ id: 12, name: "Synthetic Actor" }],
      providers: ["synthetic-provider"], country: "NL", status: "watchable_here",
      quality: "hd", score_min: "7.0", sort_by: "year_desc", watched: "watched",
      access: "subscription", duration_min: "61", duration_max: "120",
      audio_languages: "en", subtitle_languages: "it", provider_categories: ["major"],
    };
    const { onChange, apply, reset } = setup(active);
    const input = screen.getByPlaceholderText("Search by title...");
    await user.clear(input);
    await user.type(input, "staged title");
    expect(onChange).not.toHaveBeenCalled();
    expect(reset()).toBeEnabled();
    await user.click(reset());
    expect(onChange).toHaveBeenCalledTimes(1);
    expect(onChange).toHaveBeenCalledWith(BASE);
    expect(input).toHaveValue("");
    expect(screen.getByLabelText("Watched status")).toHaveValue("all");
    expect(screen.queryByText("Synthetic Actor")).not.toBeInTheDocument();
    expect(apply()).toBeDisabled();
    expect(reset()).toBeDisabled();
  });

  it("clears draft-only edits locally without an applied-filters callback", async () => {
    const user = userEvent.setup();
    const { onChange, apply, reset } = setup();
    await user.type(screen.getByPlaceholderText("Search by title..."), "matrix");
    await user.click(screen.getByRole("button", { name: "Movies" }));
    await user.selectOptions(screen.getByLabelText("Watched status"), "watched");
    expect(reset()).toBeEnabled();
    await user.click(reset());
    expect(screen.getByPlaceholderText("Search by title...")).toHaveValue("");
    expect(screen.getByLabelText("Watched status")).toHaveValue("all");
    expect(apply()).toBeDisabled();
    expect(reset()).toBeDisabled();
    expect(onChange).not.toHaveBeenCalled();
  });

  it("does not write VPN or other preferences when resetting filter state", async () => {
    const user = userEvent.setup();
    const { reset } = setup({ q: "active" });
    const vpn = screen.getByRole("checkbox", { name: "I can use a VPN" });
    await waitFor(() => expect(vpn).toBeChecked());
    await user.type(screen.getByPlaceholderText("Search by title..."), " edited");
    const writesBefore = preferenceWriteCount();
    await user.click(reset());
    expect(vpn).toBeChecked();
    expect(preferenceWriteCount()).toBe(writesBefore);
  });

  it("Reset is inert when there is nothing to clear", async () => {
    const { onChange, reset } = setup();

    expect(reset()).toBeDisabled();
    // Force the click anyway: a disabled button must not emit.
    reset().click();
    await Promise.resolve();
    expect(onChange).not.toHaveBeenCalled();
  });

  it("re-seeds the draft when the parent replaces the applied filters", async () => {
    const user = userEvent.setup();
    const onChange = vi.fn();

    const { rerender } = render(
      React.createElement(FilterBar, {
        filters: { ...BASE, q: "alien" },
        onChange,
        showStatusFilter: true,
      })
    );

    // Type into the draft without applying.
    await user.clear(screen.getByPlaceholderText("Search by title..."));
    await user.type(screen.getByPlaceholderText("Search by title..."), "draft");
    expect((screen.getByPlaceholderText("Search by title...") as HTMLInputElement).value).toBe("draft");

    // The parent pushes a different applied value (e.g. "Clear filters").
    rerender(
      React.createElement(FilterBar, {
        filters: { ...BASE, q: "blade runner" },
        onChange,
        showStatusFilter: true,
      })
    );

    await Promise.resolve();
    expect(
      (screen.getByPlaceholderText("Search by title...") as HTMLInputElement).value
    ).toBe("blade runner");
    expect(onChange).not.toHaveBeenCalled();
    expect(screen.getByRole("button", { name: "Apply filters" })).toBeDisabled();
  });

  it("keeps an unapplied draft when the parent re-sends the same applied value", async () => {
    const user = userEvent.setup();
    const onChange = vi.fn();

    const filters = { ...BASE, q: "alien" };
    const { rerender } = render(
      React.createElement(FilterBar, { filters, onChange, showStatusFilter: true })
    );

    await user.type(screen.getByPlaceholderText("Search by title..."), "!");
    expect(onChange).not.toHaveBeenCalled();

    // Parent echoes the unchanged applied value — must not clobber the draft.
    rerender(
      React.createElement(FilterBar, {
        filters: { ...filters },
        onChange,
        showStatusFilter: true,
      })
    );

    await Promise.resolve();
    expect(
      (screen.getByPlaceholderText("Search by title...") as HTMLInputElement).value
    ).toBe("alien!");
    expect(onChange).not.toHaveBeenCalled();
    expect(screen.getByRole("button", { name: "Apply filters" })).toBeEnabled();
  });
});
