import { act, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import SubscriptionsPage from "@/app/subscriptions/page";

const name = "Refresh my subscriptions";
const queued = { slug: "raiplay", name: "RaiPlay", result: "queued", work_id: 1 };

async function setup(post: () => Promise<Response>, subscribed = true) {
  const provider = {
    id: 1, name: "RaiPlay", slug: "raiplay", category: "bvod", is_enabled: true,
    is_subscribed: subscribed, refresh_kind: "catalogue", refreshing: false, last_run_error: "",
  };
  const fetcher = vi.fn(async (url: string, init?: RequestInit) => {
    if (url === "/api/subscriptions/refresh/" && init?.method === "POST") return post();
    return Response.json([provider]);
  });
  vi.stubGlobal("fetch", fetcher);
  render(<SubscriptionsPage />);
  const button = await screen.findByRole("button", { name });
  return { provider, button, fetcher };
}

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

it("explains why refresh is disabled with no subscriptions", async () => {
  const { button } = await setup(vi.fn(), false);
  expect(button).toBeDisabled();
  expect(button).toHaveAccessibleDescription(/subscribe to a service/i);
});

it("blocks duplicate presses and reports service counts and skip reasons", async () => {
  let resolve!: (response: Response) => void;
  const post = vi.fn(() => new Promise<Response>((done) => { resolve = done; }));
  const { button } = await setup(post);
  fireEvent.click(button);
  expect(button).toBeDisabled();
  fireEvent.click(button);
  expect(post).toHaveBeenCalledTimes(1);
  resolve(Response.json({ results: [queued,
    { ...queued, slug: "shared", name: "Shared" },
    { slug: "tubi", name: "Tubi", result: "already_running", work_id: 2 },
    { slug: "other", name: "Other", result: "skipped", reason: "Service is disabled." },
  ] }));
  expect(await screen.findByText(/2 queued, 1 already running/)).toBeVisible();
  expect(screen.getByText(/Other: Service is disabled/)).toBeVisible();
  expect(button).toBeEnabled();
});

it("reports failed admission and allows retry", async () => {
  const { button } = await setup(async () => Response.json({ error: "Queue unavailable" }, { status: 503 }));
  fireEvent.click(button);
  expect(await screen.findByText(/Queue unavailable/)).toBeVisible();
  expect(button).toBeEnabled();
});

it("shows a later worker failure on the card", async () => {
  const { provider, button } = await setup(async () => Response.json({ results: [queued] }));
  provider.refreshing = true;
  vi.useFakeTimers();
  await act(async () => { fireEvent.click(button); });
  expect(screen.getByText("Refreshing…")).toBeVisible();
  provider.refreshing = false;
  provider.last_run_error = "Collector stopped";
  await act(() => vi.advanceTimersByTimeAsync(2500));
  expect(screen.getByText("Collector stopped")).toBeVisible();
});

it("stops polling after eleven minutes and tells the viewer to check back", async () => {
  const { provider, button, fetcher } = await setup(async () => Response.json({ results: [queued] }));
  provider.refreshing = true;
  vi.useFakeTimers();
  await act(async () => { fireEvent.click(button); });
  for (let i = 0; i < 84; i++) {
    await act(() => vi.advanceTimersByTimeAsync(i < 24 ? 2500 : 10000));
  }
  expect(screen.getByText(/still running.*check back later/i)).toBeVisible();
  const calls = fetcher.mock.calls.length;
  await act(() => vi.advanceTimersByTimeAsync(20000));
  expect(fetcher).toHaveBeenCalledTimes(calls);
});
