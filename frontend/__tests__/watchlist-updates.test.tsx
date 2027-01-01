import { afterEach, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import WatchlistUpdates from "@/components/watchlist/WatchlistUpdates";

const first = {
  id: 1, title: "First", content_type: "series", tmdb_id: 7, poster_path: "",
  provider_name: "Service", country: "NL", needs_vpn: true, is_read: false,
  watchable_now: false, found_at: "2026-12-31T12:00:00Z",
};
const second = { ...first, id: 2, title: "Second", needs_vpn: false, watchable_now: true };
const fetchMock = vi.fn();
afterEach(() => {
  vi.unstubAllGlobals();
  fetchMock.mockReset();
});

async function open(results = [first]) {
  const user = userEvent.setup();
  vi.stubGlobal("fetch", fetchMock);
  fetchMock.mockResolvedValueOnce(Response.json({ results, unread_count: results.length, has_next: false }));
  render(<WatchlistUpdates />);
  const button = await screen.findByRole("button", { name: results.length ? `Updates (${results.length})` : "Updates" });
  button.focus();
  await user.keyboard("{Enter}");
  return { user, button };
}

it("groups messages by day", async () => {
  const { user, button } = await open([first, second, { ...first, id: 3, found_at: "2026-12-30T12:00:00Z" }]);
  expect(screen.getByRole("heading", { name: "Updates" })).toHaveFocus();
  expect(screen.getByRole("heading", { name: "2 titles first seen on 31 Dec" })).toBeVisible();
  expect(screen.getAllByText("First seen on Service on 31 Dec")).toHaveLength(2);
  expect(screen.getByText("First seen on Service on 30 Dec")).toBeVisible();
  expect(fetchMock).toHaveBeenCalledTimes(1);
  await user.keyboard("{Escape}");
  expect(button).toHaveFocus();
});

it("updates the number after reading", async () => {
  const { user, button } = await open();
  fetchMock.mockResolvedValueOnce(Response.json({ entry: { ...first, is_read: true }, unread_count: 0 }));
  await user.click(screen.getByRole("button", { name: "Mark read" }));
  expect(button).toHaveTextContent(/^Updates$/);
  expect(screen.getByRole("button", { name: "Mark unread" })).toBeVisible();
});

it("says when a title is not confirmed now", async () => {
  await open();
  expect(screen.getByText("Not confirmed now")).toBeVisible();
  expect(screen.getByText(/NL.*VPN needed/)).toBeVisible();
  expect(screen.getByRole("link", { name: "First" })).toHaveAttribute("href", "/tv/7");
});

it("keeps an entry when an action fails", async () => {
  const { user, button } = await open();
  fetchMock.mockResolvedValueOnce(new Response(null, { status: 500 }));
  await user.click(screen.getByRole("button", { name: "Dismiss" }));
  expect(screen.getByRole("alert")).toBeVisible();
  expect(screen.getByText("First")).toBeVisible();
  expect(button).toHaveTextContent("Updates (1)");
});

it("marks all read and explains an empty list after dismissal", async () => {
  const { user, button } = await open();
  fetchMock.mockResolvedValueOnce(Response.json({ unread_count: 0 }));
  await user.click(screen.getByRole("button", { name: "Mark all read" }));
  expect(fetchMock).toHaveBeenLastCalledWith("/api/watchlist/updates/read-all/", expect.objectContaining({ method: "POST" }));
  expect(button).toHaveTextContent(/^Updates$/);
  expect(screen.getByRole("button", { name: "Mark unread" })).toBeVisible();
  fetchMock.mockResolvedValueOnce(Response.json({ unread_count: 0 }));
  await user.click(screen.getByRole("button", { name: "Dismiss" }));
  expect(screen.getByText(/^Updates appear when/)).toBeVisible();
  expect(screen.getByRole("heading", { name: "Updates" })).toHaveFocus();
});
